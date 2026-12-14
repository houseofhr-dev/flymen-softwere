from django.utils import timezone
from .reports import render_report


def render_notices_pdf(rows, scope):
    return render_report('studio/notice_pdf.html', {
        'rows': rows, 'scope': scope.capitalize(),
        'generated': timezone.localtime().strftime('%d %b %Y, %I:%M %p IST'),
    })
