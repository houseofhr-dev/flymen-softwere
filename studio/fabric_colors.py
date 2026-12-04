import re
from django.core.exceptions import PermissionDenied, ValidationError
from .access import employee_for
from .models import FabricColor, Order
from .production import checked_order, text, stamp


def selected(ids, book):
    if not isinstance(ids, list) or len(ids) > 30 or any(type(i) is not int for i in ids):
        raise ValidationError('Select up to 30 colours.')
    colors = list(FabricColor.objects.filter(pk__in=ids))
    existing = set(book.colors.values_list('pk', flat=True))
    if len(colors) != len(set(ids)) or any(c.archived and c.pk not in existing for c in colors):
        raise ValidationError('Select available colours.')
    return colors


def mutate(action, data, actor):
    from .services import record
    staff = employee_for(actor)
    if staff:
        if data.get('id') or action != 'fabric_color.save':
            raise PermissionDenied('Only owners can manage existing colours.')
        checked_order(record(Order, data.get('order')), actor)
    item = record(FabricColor, data['id']) if data.get('id') else FabricColor()
    if action == 'fabric_color.save':
        item.name = text(data.get('name'), 'Colour name', 60, True)
        if FabricColor.objects.filter(name__iexact=item.name).exclude(pk=item.pk).exists():
            raise ValidationError('This colour already exists. Select it or use another name.')
        value = str(data.get('hex', ''))
        if not re.fullmatch(r'#[0-9a-fA-F]{6}', value):
            raise ValidationError('Choose a valid colour.')
        item.hex = value.lower()
    elif action in ('fabric_color.archive', 'fabric_color.restore') and item.pk:
        item.archived = action.endswith('archive')
    else:
        raise ValidationError('Unknown colour action.')
    stamp(item, actor)
    return f'Colour saved · {item.name}'
