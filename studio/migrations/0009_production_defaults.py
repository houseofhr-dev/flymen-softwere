from decimal import Decimal
from django.db import migrations


def populate(apps, schema_editor):
    Stage = apps.get_model('studio', 'StageDefinition')
    Order = apps.get_model('studio', 'Order')
    OrderStage = apps.get_model('studio', 'OrderStage')
    Bill = apps.get_model('studio', 'OrderBill')
    defaults = []
    for position, (code, name) in enumerate([
        ('cutting', 'Cutting'), (None, 'Stitching'), (None, 'Printing'), ('costing', 'Costing'), ('billing', 'Billing')
    ], 1):
        stage = Stage.objects.filter(code=code).first() if code else Stage.objects.filter(name__iexact=name).first()
        if not stage:
            stage = Stage.objects.create(name=name, code=code, position=position)
        stage.position, stage.is_default = position, True
        stage.save(update_fields=['position', 'is_default'])
        defaults.append(stage)
    for order in Order.objects.all().iterator():
        for stage in defaults:
            OrderStage.objects.get_or_create(order=order, definition=stage, defaults={'position': stage.position})
        rows = list(OrderStage.objects.filter(order=order).select_related('definition').order_by('definition__position', 'id'))
        for position, row in enumerate(rows, 1):
            row.position = position
            row.save(update_fields=['position'])
        # Preserve previously posted customer charges as an applied legacy bill.
        if order.quantity and order.unit_price and order.status not in ('draft', 'cancelled'):
            amount = order.quantity * order.unit_price
            customer = order.customer
            Bill.objects.create(order=order, date=order.placed_on, quantity=order.quantity,
                expense_total=Decimal('0.00'), total=amount, created_by=order.created_by or 'Earlier record',
                updated_by=order.updated_by or 'Earlier record', snapshot={
                    'legacy': True, 'order_number': order.code or f'FL-{order.pk:04d}', 'order_name': order.title,
                    'customer': customer.name, 'phone': customer.phone, 'address': customer.address,
                    'lines': [{'name': order.title, 'final': order.quantity, 'rate': str(order.unit_price), 'amount': str(amount)}],
                })
        order.pricing_mode = 'production'
        order.save(update_fields=['pricing_mode'])


class Migration(migrations.Migration):
    dependencies = [('studio', '0008_order_pricing_mode_stagedefinition_is_default_and_more')]
    operations = [migrations.RunPython(populate, migrations.RunPython.noop)]
