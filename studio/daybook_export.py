import csv
from decimal import Decimal
from django.http import HttpResponse
from django.views.decorators.http import require_GET
from .access import owners_only
from .views import api_auth, safe_csv
from .services import snapshot
from .daybook import filtered
from .production_export import pdf


@require_GET
@api_auth
@owners_only
def export(request):
    rows = filtered(snapshot(user=request.user)['daybook'], request.GET)
    receipts = sum((Decimal(r['amount']) for r in rows if r['kind'] == 'receipt' and not r['void']), Decimal('0'))
    payments = sum((Decimal(r['amount']) for r in rows if r['kind'] == 'payment' and not r['void']), Decimal('0'))
    credit = sum((Decimal(r['amount']) for r in rows if r['kind'] == 'credit' and not r['void']), Decimal('0'))
    if request.GET.get('format') == 'csv':
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response.write('\ufeff')
        response['Content-Disposition'] = 'attachment; filename="flymen-daybook.csv"'
        response['Cache-Control'] = 'private, no-store'
        writer = csv.writer(response)
        writer.writerow(['Date', 'Time IST', 'Number', 'Type', 'From', 'To', 'Amount INR', 'Description', 'Tags', 'Order', 'Status', 'Recorded by', 'From before', 'From after', 'To before', 'To after', 'Cash / credit', 'Used in costing'])
        for r in rows:
            balances = r.get('posting_balances', {})
            writer.writerow([safe_csv(v) for v in [r['date'], r.get('time') or '', r['number'], r['kind'], r.get('from_name',''), r.get('to_name',''), r['amount'], r.get('notes') or r.get('category',''), ', '.join(r.get('tags',[])), r.get('order_number',''), 'Reversed' if r['void'] else 'Non-cash' if r.get('non_cash') else 'Posted', r.get('actor',''), *[balances.get(side,{}).get(k,'') for side in ['from','to'] for k in ['before','after']], r.get('payment_mode','') if r['kind'] in ('payment','credit') else '', ('Yes' if r.get('include_in_cost',True) else 'No') if r['kind'] in ('payment','credit') else '']])
        return response
    # Transactions and production entries use date objects and ISO strings respectively.
    # Use the same day key for both so each day gets a single heading in the PDF.
    for row in rows:
        row['date'] = str(row['date'])
        row['time'] = str(row.get('time') or '')[:5]
    return pdf('studio/daybook_pdf.html', {'rows': rows, 'receipts': receipts, 'payments': payments, 'credit': credit, 'net': receipts-payments,
        'filters': ' · '.join(f'{k.replace("_", " ")}: {v}' for k,v in request.GET.items() if v and k!='format')}, 'flymen-daybook.pdf')
