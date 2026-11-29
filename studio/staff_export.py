from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone
from .access import employee_for
from .models import Staff


def export_rows(user, params):
    staff = employee_for(user)
    rows = Staff.objects.select_related('account', 'user').order_by('account__name')
    if staff:
        rows = rows.filter(pk=staff.pk)
        if params.get('id') and str(staff.pk) != params['id']:
            raise PermissionDenied('You can export only your own staff profile.')
    else:
        rows = rows.filter(archived=False)
    if params.get('id'):
        try:
            rows = rows.filter(pk=int(params['id']))
        except (ValueError, TypeError):
            raise ValidationError('Choose a valid staff member.')
    query = params.get('q', '').strip()
    if query:
        rows = rows.filter(Q(account__name__icontains=query) | Q(role__icontains=query) | Q(account__phone__icontains=query))
    return [{'name': s.account.name, 'role': s.role, 'phone': s.account.phone, 'email': s.account.email,
             'joined_on': s.joined_on, 'salary': format(s.salary, '.2f'),
             'username': s.user.username if s.user_id else '',
             'access': 'Active' if s.user_id and s.user.is_active else 'Disabled' if s.user_id else 'Not set'} for s in rows]


def render_staff_pdf(rows):
    from pathlib import Path
    import base64
    from weasyprint import HTML
    from weasyprint.urls import URLFetcher
    brand = Path(__file__).resolve().parent / 'static' / 'studio' / 'brand'
    wordmark = 'data:image/png;base64,' + base64.b64encode((brand / 'wordmark.png').read_bytes()).decode('ascii')
    html = render_to_string('studio/staff_pdf.html', {'rows': rows, 'wordmark': wordmark,
        'generated': timezone.localtime().strftime('%d %b %Y, %I:%M %p IST')})
    return HTML(string=html, url_fetcher=URLFetcher(allowed_protocols={'data'}, allow_redirects=False)).write_pdf()
