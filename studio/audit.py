"""Record attribution survives renames and activity clearing. Credentials are never recorded."""
from django.utils import timezone
from .models import Account, Staff, Order, Transaction, Event, Notice, RecordChange
MODELS = {'account': Account, 'staff': Staff, 'order': Order, 'transaction': Transaction, 'event': Event, 'notice': Notice}


def before(action, data):
    kind = str(action).split('.')[0]
    model = MODELS.get(kind)
    if model and data.get('id'):
        try:
            return model.objects.filter(pk=data['id']).first()
        except (ValueError, TypeError):
            return None


def record(action, data, actor, previous, message):
    kind, _, operation = str(action).partition('.')
    model = MODELS.get(kind)
    if not model:
        return False
    item = previous or (model.objects.order_by('-pk').first() if operation == 'save' else None)
    if not item:
        return False
    owner_id = getattr(item, 'owner_id', None)
    private = bool(owner_id)
    RecordChange.objects.create(owner_id=owner_id, kind=kind, record_id=item.pk, actor=actor.username,
                                action=operation, description=message[:300])
    now = timezone.now()
    values = {'updated_by': actor.username, 'updated_at': now}
    if previous is None:
        values['created_by'] = actor.username
    if operation in ('trash', 'archive') and model.objects.filter(pk=item.pk, archived=True).exists():
        values.update(deleted_by=actor.username, deleted_at=now)
    model.objects.filter(pk=item.pk).update(**values)
    if isinstance(item, Staff):
        Account.objects.filter(pk=item.account_id).update(**values)
    elif isinstance(item, Account):
        Staff.objects.filter(account=item).update(**values)
    return private
