"""Shared print renderer for Flymen reports. All images are embedded locally."""
import base64
from pathlib import Path

from django.template.loader import render_to_string
from weasyprint import HTML
from weasyprint.urls import URLFetcher


def render_report(template, context):
    logo = Path(__file__).resolve().parent / 'static' / 'studio' / 'brand' / 'wordmark.png'
    wordmark = 'data:image/png;base64,' + base64.b64encode(logo.read_bytes()).decode('ascii')
    html = render_to_string(template, {**context, 'wordmark': wordmark})
    fetcher = URLFetcher(allowed_protocols={'data'}, allow_redirects=False)
    return HTML(string=html, url_fetcher=fetcher).write_pdf()
