from django.db import migrations


def populate(apps, schema_editor):
    Stage = apps.get_model('studio', 'StageDefinition')
    Order = apps.get_model('studio', 'Order')
    OrderStage = apps.get_model('studio', 'OrderStage')
    definitions = [Stage.objects.create(code=code, name=name, position=index) for index, (code, name) in enumerate([
        ('cutting', 'Cutting'), ('costing', 'Costing'), ('billing', 'Billing')])]
    for order in Order.objects.iterator():
        order.code = f'FL-{order.pk:04d}'
        order.save(update_fields=['code'])
        for stage in definitions:
            OrderStage.objects.create(order=order, definition=stage, position=stage.position,
                                      state='active' if order.status == stage.code else 'pending')
            if order.status == stage.code:
                order.current_stage = stage
                order.save(update_fields=['current_stage'])


class Migration(migrations.Migration):
    dependencies = [('studio', '0006_stagedefinition_order_code_alter_order_quantity_and_more')]
    operations = [migrations.RunPython(populate, migrations.RunPython.noop)]
