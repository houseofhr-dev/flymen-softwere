import re
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from .access import employee_for
from .models import FabricColor, FabricPhoto, Order
from .production import checked_order, text, stamp


def selected(ids, book):
    if not isinstance(ids, list) or len(ids) > 30 or any(type(i) is not int for i in ids):
        raise ValidationError('Select up to 30 colours or fabrics.')
    colors = list(FabricColor.objects.filter(pk__in=ids))
    existing = set(book.colors.values_list('pk', flat=True))
    if len(colors) != len(set(ids)) or any(c.archived and c.pk not in existing for c in colors):
        raise ValidationError('Select available colours or fabrics.')
    return colors


def serialize(color):
    return {'id': color.pk, 'name': color.name, 'hex': color.hex, 'archived': color.archived,
            'photos': [{'id': p.pk, 'url': f'/fabric-photos/{p.pk}/'} for p in color.photos.all()]}


def mutate(action, data, actor, incoming_photos=False):
    from .services import record
    staff = employee_for(actor)
    if staff:
        if data.get('id') or action != 'fabric_color.save':
            raise PermissionDenied('Only owners can manage existing colours and fabrics.')
        checked_order(record(Order, data.get('order')), actor)
    if action == 'fabric_color.photo_delete':
        photo = record(FabricPhoto, data.get('id'))
        item = photo.fabric
        if not item.hex and item.photos.count() <= 1:
            raise ValidationError('Keep a colour or at least one fabric photo.')
        storage, path = photo.file.storage, photo.file.name
        photo.delete()
        transaction.on_commit(lambda: storage.delete(path))
    else:
        item = record(FabricColor, data['id']) if data.get('id') else FabricColor()
        if action == 'fabric_color.save':
            item.name = text(data.get('name'), 'Colour / fabric name', 60, True)
            if FabricColor.objects.filter(name__iexact=item.name).exclude(pk=item.pk).exists():
                raise ValidationError('This name already exists. Select it or use another name.')
            value = str(data.get('hex', ''))
            if value and not re.fullmatch(r'#[0-9a-fA-F]{6}', value):
                raise ValidationError('Choose a valid colour.')
            if not value and not incoming_photos and not (item.pk and item.photos.exists()):
                raise ValidationError('Choose a colour or upload at least one fabric photo.')
            item.hex = value.lower()
        elif action in ('fabric_color.archive', 'fabric_color.restore') and item.pk:
            item.archived = action.endswith('archive')
        else:
            raise ValidationError('Unknown colour action.')
    stamp(item, actor)
    return f'Fabric saved · {item.name}'
