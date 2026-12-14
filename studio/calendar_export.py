"""A compact Flymen month grid and a complete, paginated event register."""
import base64
import calendar
from collections import defaultdict
from datetime import date
from pathlib import Path

from django.template.loader import render_to_string
from django.utils import timezone

from .models import Event, Order
from .production import order_status_label
from .services import period


def calendar_context(month=None, user=None, selected_scope=None):
    from .access import employee_for
    staff = employee_for(user)
    from .planning import scope
    selected_scope = scope(selected_scope or 'company')
    start = period(month)
    end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    entries = [
        {'date': event.date, 'title': event.title, 'kind': event.get_kind_display(),
         'status': 'Completed' if event.completed else 'Pending', 'completed': event.completed,
         'notes': event.notes, 'context': '', 'created_by': event.created_by or 'Earlier record', 'updated_by': event.updated_by, 'updated_at': event.updated_at, 'source': 'event', 'id': event.pk}
        for event in Event.objects.filter(owner=user if selected_scope == 'personal' else None, archived=False, date__gte=start, date__lt=end)
    ]
    orders = Order.objects.filter(archived=False, due_on__gte=start, due_on__lt=end).exclude(
        status__in=['draft', 'cancelled', 'delivered']).select_related('customer')
    if selected_scope == 'personal':
        orders = orders.none()
    if staff:
        orders = orders.filter(assigned_staff=staff)
    entries.extend(
        {'date': order.due_on, 'title': f'{order.number} · {order.title}', 'kind': 'Order delivery',
         'status': order_status_label(order, staff), 'completed': False, 'notes': order.notes,
         'context': order.customer.name + (f' · {order.quantity} pieces' if order.quantity is not None else ''), 'created_by': order.created_by or 'Earlier record', 'updated_by': order.updated_by, 'updated_at': order.updated_at, 'source': 'order', 'id': order.pk}
        for order in orders
    )
    entries.sort(key=lambda row: (row['date'], row['title'].casefold(), row['source'], row['id']))
    by_day = defaultdict(list)
    for entry in entries:
        by_day[entry['date'].day].append(entry)
    today = timezone.localdate()
    weeks = []
    for week in calendar.Calendar(firstweekday=calendar.MONDAY).monthdayscalendar(start.year, start.month):
        weeks.append([{
            'day': day, 'today': bool(day) and date(start.year, start.month, day) == today,
            'preview': by_day[day][:2], 'more': max(0, len(by_day[day]) - 2),
        } for day in week])
    return {
        'scope': selected_scope.capitalize(),
        'period': start.strftime('%Y-%m'), 'month_title': start.strftime('%B %Y'),
        'weeks': weeks, 'weekdays': ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'],
        'cell_height': {4: 42, 5: 34, 6: 28}[len(weeks)], 'entries': entries,
        'event_count': sum(row['source'] == 'event' for row in entries),
        'order_count': sum(row['source'] == 'order' for row in entries),
        'generated': timezone.localtime().strftime('%d %b %Y, %I:%M %p IST'),
    }


def render_calendar_html(context):
    brand = Path(__file__).resolve().parent / 'static' / 'studio' / 'brand'
    images = {key: 'data:image/png;base64,' + base64.b64encode((brand / name).read_bytes()).decode('ascii')
              for key, name in [('symbol', 'logo.png'), ('wordmark', 'wordmark.png')]}
    return render_to_string('studio/calendar_pdf.html', {**context, **images})


def render_calendar_pdf(context):
    from weasyprint import HTML
    from weasyprint.urls import URLFetcher

    return HTML(string=render_calendar_html(context), url_fetcher=URLFetcher(
        allowed_protocols={'data'}, allow_redirects=False)).write_pdf()
