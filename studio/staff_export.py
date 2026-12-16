from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q, Sum
from django.utils import timezone
from .reports import render_report
from .access import employee_for
from .models import Staff, Transaction
from .services import period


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
    records = list(rows)
    result = [{'name': s.account.name, 'role': s.role, 'phone': s.account.phone, 'email': s.account.email,
             'joined_on': s.joined_on, 'salary': format(s.salary, '.2f'),
             'username': s.user.username if s.user_id else '',
             'access': 'Active' if s.user_id and s.user.is_active else 'Disabled' if s.user_id else 'Not set'} for s in records]
    if params.get('id') or staff:
        if not result:
            raise ValidationError('Staff member unavailable.')
        selected = period(params.get('month'))
        member = records[0]
        paid = Transaction.objects.filter(to_account=member.account, void=False, kind='payment',
                                          date__year=selected.year, date__month=selected.month).aggregate(total=Sum('amount'))
        orders = member.assigned_orders.filter(archived=False).exclude(status__in=['cancelled', 'draft']).order_by('-placed_on')
        result[0].update(month=selected.strftime('%B %Y'), paid=format(paid['total'] or 0, '.2f'),
                         assignments=[{'number': o.number, 'title': o.title, 'date': o.placed_on} for o in orders])
    return result


def render_staff_pdf(rows):
    return render_report('studio/staff_pdf.html', {
        'rows': rows, 'detail': rows[0] if rows and 'assignments' in rows[0] else None,
        'generated': timezone.localtime().strftime('%d %b %Y, %I:%M %p IST'),
    })
