from django.db import migrations


def populate(apps, schema_editor):
    Color = apps.get_model('studio', 'FabricColor')
    Book = apps.get_model('studio', 'CuttingBook')
    for book in Book.objects.using(schema_editor.connection.alias).all():
        for row in book.rows:
            name = str(row.get('color', '')).strip()[:60]
            if not name or name == 'Product':
                continue
            color = Color.objects.using(schema_editor.connection.alias).filter(name__iexact=name).first()
            if color is None:
                color = Color.objects.using(schema_editor.connection.alias).create(name=name, hex='#808080', created_by=book.created_by, updated_by=book.updated_by)
            book.colors.add(color)


class Migration(migrations.Migration):
    dependencies = [('studio', '0010_daybookhidden_fabriccolor_transactiontag_and_more')]
    operations = [migrations.RunPython(populate, migrations.RunPython.noop)]
