from django.template.loader import render_to_string
from django.utils import timezone


def render_notices_pdf(rows, scope):
    from pathlib import Path
    import base64
    from weasyprint import HTML
    from weasyprint.urls import URLFetcher
    brand = Path(__file__).resolve().parent / 'static' / 'studio' / 'brand'
    wordmark = 'data:image/png;base64,' + base64.b64encode((brand / 'wordmark.png').read_bytes()).decode('ascii')
    html = render_to_string('studio/notice_pdf.html', {'rows': rows, 'scope': scope.capitalize(), 'wordmark': wordmark,
        'generated': timezone.localtime().strftime('%d %b %Y, %I:%M %p IST')})
    return HTML(string=html, url_fetcher=URLFetcher(allowed_protocols={'data'}, allow_redirects=False)).write_pdf()
