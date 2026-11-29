from decimal import Decimal
from django.core.exceptions import ValidationError
from django.template.loader import render_to_string
from django.utils import timezone
from .services import snapshot


def export_data(user, params):
    accounts = snapshot(user=user)['accounts']
    detail = bool(params.get('id'))
    term = params.get('q', '').strip().lower()
    if detail:
        try:
            selected = next(a for a in accounts if a['id'] == int(params['id']))
        except (StopIteration, ValueError, TypeError):
            raise ValidationError('Choose an available account.')
        accounts = [selected]
        for key in ('from', 'to'):
            if params.get(key):
                from datetime import date
                try:
                    date.fromisoformat(params[key])
                except ValueError:
                    raise ValidationError('Choose valid ledger dates.')
        selected['ledger'] = [r for r in selected['ledger'] if
            (not params.get('from') or r['date'] >= params['from']) and
            (not params.get('to') or r['date'] <= params['to']) and
            (not term or any(term in str(r.get(key, '')).lower() for key in ('description', 'kind', 'actor')))]
    else:
        accounts = [a for a in accounts if not a['archived'] and
                    (not params.get('account_type') or a['type_key'] == params['account_type']) and
                    (not term or any(term in str(a.get(k, '')).lower() for k in ('name', 'phone', 'email', 'type_name', 'pin_code', 'address', 'locality', 'district', 'state')))]
        balance = params.get('balance')
        if balance:
            if balance not in ('positive', 'negative', 'zero'):
                raise ValidationError('Choose a valid balance filter.')
            accounts = [a for a in accounts if (Decimal(a['balance']) > 0 if balance == 'positive' else Decimal(a['balance']) < 0 if balance == 'negative' else Decimal(a['balance']) == 0)]
        sorting = params.get('sort', '')
        accounts.sort(key=lambda a: Decimal(a['balance']) if sorting.startswith('balance-') else a['name'].casefold(), reverse=sorting.endswith('desc'))
    for account in accounts:
        account['full_address'] = ', '.join(str(account[k]) for k in ('address', 'locality', 'district', 'state', 'pin_code') if account[k])
    return {'rows': accounts, 'detail': detail, 'title': accounts[0]['name'] if detail else 'Accounts',
            'from_date': params.get('from', ''), 'to_date': params.get('to', ''),
            'generated': timezone.localtime().strftime('%d %b %Y, %I:%M %p IST')}


def render_pdf(context):
    from pathlib import Path
    import base64
    from weasyprint import HTML
    from weasyprint.urls import URLFetcher
    brand = Path(__file__).resolve().parent / 'static' / 'studio' / 'brand' / 'wordmark.png'
    context = {**context, 'wordmark': 'data:image/png;base64,' + base64.b64encode(brand.read_bytes()).decode('ascii')}
    return HTML(string=render_to_string('studio/account_pdf.html', context),
                url_fetcher=URLFetcher(allowed_protocols={'data'}, allow_redirects=False)).write_pdf()
