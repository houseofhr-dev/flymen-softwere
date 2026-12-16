import base64
import csv
from decimal import Decimal
from django.http import HttpResponse, JsonResponse
from django.core.exceptions import PermissionDenied, ValidationError
from django.views.decorators.http import require_GET
from .models import Order, OrderBill, FabricPhoto
from .production import checked_order, details, active_bill
from .views import api_auth, safe_csv
from .access import owners_only
from .reports import render_report


def pdf(template, context, filename):
    output = render_report(template, context)
    response = HttpResponse(output, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response['Cache-Control'] = 'private, no-store'
    return response


@require_GET
@api_auth
def cutting(request, order_id):
    try:
        order = Order.objects.select_related('customer').get(pk=order_id)
        checked_order(order, request.user, writable=False)
        books = details(order, staff=True)['production']['books']
        if request.GET.get('book'):
            books = [b for b in books if str(b['id']) == request.GET['book']]
        if not books:
            raise ValidationError('No cutting book is available for this selection.')
        sizes = list(dict.fromkeys(size for book in books for size in book['sizes']))
        for book in books:
            book['values'] = [sum(r['quantities'].get(size, 0) for r in book['rows']) for size in sizes]
            book['color_names'] = ', '.join(c['name'] for c in book['colors']) or ', '.join(dict.fromkeys(r['color'] for r in book['rows'] if r['color'] != 'Product'))
        if request.GET.get('format') == 'csv':
            response = HttpResponse(content_type='text/csv; charset=utf-8')
            response.write('\ufeff')
            response['Content-Disposition'] = f'attachment; filename="flymen-cutting-{order.pk}.csv"'
            response['Cache-Control'] = 'private, no-store'
            writer = csv.writer(response)
            writer.writerow(['Order', safe_csv(order.number), safe_csv(order.title)])
            writer.writerow(['Product', 'Colours', 'Weight (kg)', *[safe_csv(s) for s in sizes], 'Expected pieces', 'Change', 'Final pieces', 'Notes', 'Weight adjustment reason', 'Updated by', 'Fabric photo links'])
            for book in books:
                writer.writerow([safe_csv(book['name']), safe_csv(book['color_names']), book['total_weight'], *book['values'], book['expected'], book['change'], book['final'], safe_csv(book['notes']), safe_csv(book['weight_reason']), safe_csv(book['updated_by']), '; '.join(request.build_absolute_uri(photo['url']) for color in book['colors'] for photo in color['photos'])])
            return response
        photo_ids = {p['id'] for b in books for c in b['colors'] for p in c['photos']}
        images = {}
        for photo in FabricPhoto.objects.filter(pk__in=photo_ids):
            with photo.file.open('rb') as handle:
                images[photo.pk] = 'data:image/jpeg;base64,' + base64.b64encode(handle.read()).decode()
        for book in books:
            for color in book['colors']:
                for photo in color['photos']:
                    photo['data'] = images[photo['id']]
        totals = {key: sum(b[key] for b in books) for key in ('expected', 'change', 'final')}
        totals['weight'] = sum(Decimal(b['total_weight']) for b in books)
        totals['sizes'] = [sum(column) for column in zip(*(b['values'] for b in books))]
        return pdf('studio/cutting_pdf.html', {
            'order': order, 'books': books, 'sizes': sizes, 'totals': totals, 'large': len(sizes) > 12,
        }, f'flymen-cutting-{order.pk}.pdf')
    except Order.DoesNotExist:
        return JsonResponse({'error': 'Order unavailable.'}, status=404)
    except PermissionDenied as error:
        return JsonResponse({'error': str(error)}, status=403)
    except ValidationError as error:
        return JsonResponse({'error': ' '.join(error.messages)}, status=400)


@require_GET
@api_auth
@owners_only
def report(request, order_id):
    try:
        order = Order.objects.select_related('customer').prefetch_related('bills', 'assigned_staff__account').get(pk=order_id)
    except Order.DoesNotExist:
        return JsonResponse({'error': 'Order unavailable.'}, status=404)
    if not active_bill(order):
        return JsonResponse({'error': 'Apply the bill before exporting the order report.'}, status=400)
    production = details(order)['production']
    return pdf('studio/order_report_pdf.html', {
        'order': order, 'bill': production['bill'], 'production': production,
        'team': ', '.join(s.account.name for s in order.assigned_staff.all()),
    }, f'flymen-order-report-{order.pk}.pdf')


@require_GET
@api_auth
@owners_only
def bill(request, bill_id):
    try:
        item = OrderBill.objects.select_related('order').get(pk=bill_id)
    except OrderBill.DoesNotExist:
        return JsonResponse({'error': 'Bill unavailable.'}, status=404)
    return pdf('studio/bill_pdf.html', {'bill': item, 'data': item.snapshot}, f'flymen-bill-{item.pk}.pdf')
