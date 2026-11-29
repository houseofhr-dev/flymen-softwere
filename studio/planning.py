"""Company planning is shared; personal planning belongs only to its signed-in owner."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.forms.models import model_to_dict
from .models import Event, Notice, RecordChange
from .forms import EventForm, NoticeForm
from .access import employee_for


def scope(value):
    value = value or 'company'
    if value not in ('company', 'personal'):
        raise ValidationError('Choose Personal or Company.')
    return value


def visible(model, user):
    return model.objects.filter(Q(owner__isnull=True) | Q(owner=user)) if user else model.objects.filter(owner__isnull=True)


def editable(item, user):
    if item.owner_id:
        return item.owner_id == user.pk
    return not employee_for(user) or item.author_id == user.pk


def rows(model, user):
    records = list(visible(model, user).order_by('-pk'))
    kind = 'event' if model is Event else 'notice'
    changes = {}
    for change in visible(RecordChange, user).filter(kind=kind, record_id__in=[r.pk for r in records]):
        changes.setdefault(change.record_id, []).append({'actor': change.actor, 'action': change.action, 'date': change.created_at})
    return [{**model_to_dict(item, exclude=['owner', 'author']), 'scope': 'personal' if item.owner_id else 'company',
             'can_edit': editable(item, user) if user else False,
             'history': changes.get(item.pk, [])} for item in records]


def mutate(action, data, actor):
    from .services import validate
    kind, operation = action.split('.', 1)
    model, form_type = (Event, EventForm) if kind == 'event' else (Notice, NoticeForm)
    item = None
    if data.get('id'):
        try:
            item = visible(model, actor).get(pk=data['id'])
        except (model.DoesNotExist, ValueError, TypeError):
            raise PermissionDenied('This item is not available to you.')
        if not editable(item, actor):
            raise PermissionDenied('Only its author or an owner can change a company item.')
        if 'scope' in data and scope(data['scope']) != ('personal' if item.owner_id else 'company'):
            raise ValidationError('A saved item stays in its original calendar.')
    if operation == 'save':
        if item and item.archived:
            raise ValidationError('Restore this item from the recycle bin first.')
        creating = item is None
        selected = scope(data.get('scope', 'company'))
        item = validate(form_type(data, instance=item)).save(commit=False)
        if creating:
            item.owner = actor if selected == 'personal' else None
            item.author = actor
        item.save()
        return f'{kind.capitalize()} saved · {item.title}'
    if item is None:
        raise ValidationError('Choose an item.')
    if operation == 'complete' and model is Event:
        if item.archived:
            raise ValidationError('Restore this event first.')
        item.completed = not item.completed
        item.save(update_fields=['completed'])
    elif operation in ('trash', 'restore', 'archive'):
        item.archived = not item.archived if operation == 'archive' else operation == 'trash'
        item.save(update_fields=['archived'])
    elif operation == 'delete':
        if not item.archived:
            raise ValidationError('Move this item to the recycle bin first.')
        item.delete()
    else:
        raise ValidationError('Unknown planning action.')
    return f'{kind.capitalize()} {operation} · {item.title}'
