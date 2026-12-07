from django.db import migrations


def copy_stage_identity(apps, schema_editor):
    Stage = apps.get_model('studio', 'OrderStage')
    for stage in Stage.objects.using(schema_editor.connection.alias).select_related('definition'):
        if stage.definition_id:
            stage.name = stage.definition.name
            stage.code = stage.definition.code if stage.definition.code in ('cutting', 'costing', 'billing') else ''
            stage.save(update_fields=['name', 'code'])
    apps.get_model('studio', 'Order').objects.using(schema_editor.connection.alias).update(current_stage=None)


class Migration(migrations.Migration):
    dependencies = [('studio', '0012_fabricphoto_remove_orderstage_one_stage_per_order_and_more')]
    operations = [migrations.RunPython(copy_stage_identity, migrations.RunPython.noop)]
