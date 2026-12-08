"""Recycle existing records while protecting the ledger and linked staff accounts."""
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction
from django.db.models import Q
from .models import Account, Staff, Event, Notice, Order, RecordChange

MODELS = {'account': Account, 'staff': Staff, 'event': Event, 'notice': Notice, 'order': Order}


def deletion_reason(item):
    if not item.archived:
        return 'Move this record to the recycle bin first.'
    if isinstance(item, Order):
        if item.transactions.exists() or item.bills.exists() or item.quantity is not None or item.unit_price is not None:
            return 'Financial history is protected, including reversed entries. Restore the order to use it again.'
        work_history = RecordChange.objects.filter(kind='order', record_id=item.pk).filter(
            Q(action__startswith='production_stage.') | Q(action__startswith='cutting.') |
            Q(action__startswith='quantity.') | Q(action__startswith='costing.') | Q(action__startswith='bill.') |
            Q(action='save', description__startswith='Stage updated'))
        if item.cutting_books.exists() or item.stages.exclude(state='pending').exists() or item.stages.exclude(notes='').exists() or item.stages.filter(quantity_changes__isnull=False).exists() or work_history.exists():
            return 'Production history is protected. Restore the order to use it again.'
        return ''
    account = item.account if isinstance(item, Staff) else item if isinstance(item, Account) else None
    if account:
        staff = item if isinstance(item, Staff) else getattr(account, 'staff_profile', None)
        if staff and staff.commissions.exists():
            return 'Linked commission history. Restore this staff account to use it again.'
        if not account.archived:
            return 'Move the linked account to the recycle bin first.'
        if account.orders.exists() or account.incoming.exists() or account.outgoing.exists() or account.opening_entries.exists():
            return 'Linked financial history. Restore this record to use it again.'
        if account.opening_balance != 0:
            return 'Has an opening balance. Restore this record to review it.'
    return ''


def items(actor=None):
    rows = []
    for account in Account.objects.filter(archived=True).select_related('staff_profile'):
        staff = getattr(account, 'staff_profile', None)
        item = staff if staff else account
        reason = deletion_reason(item)
        if staff and actor and not actor.is_superuser:
            reason = 'Only a superuser can manage staff.'
        rows.append({'id': item.pk, 'kind': 'staff' if staff else 'account', 'name': account.name,
                     'can_delete': not reason, 'reason': reason, 'deleted_by': item.deleted_by, 'deleted_at': item.deleted_at})
    from .planning import visible, editable
    for model, kind in ((Event, 'event'), (Notice, 'notice')):
        for event in visible(model, actor).filter(archived=True).order_by('-pk'):
            allowed = editable(event, actor) if actor else True
            rows.append({'id': event.pk, 'kind': kind, 'name': event.title, 'can_delete': allowed, 'reason': '' if allowed else 'Only its author or an owner can manage this item.',
                         'scope': 'personal' if event.owner_id else 'company', 'deleted_by': event.deleted_by, 'deleted_at': event.deleted_at})
    from .access import employee_for
    if not employee_for(actor):
        for order in Order.objects.filter(archived=True).order_by('-deleted_at', '-pk'):
            reason = deletion_reason(order)
            rows.append({'id': order.pk, 'kind': 'order', 'name': f'{order.number} · {order.title}',
                         'can_delete': not reason, 'reason': reason, 'deletion_reason': order.deletion_reason,
                         'deleted_by': order.deleted_by, 'deleted_at': order.deleted_at})
    return rows


def remove(item, order_confirmed=False):
    reason = deletion_reason(item)
    if reason:
        raise ValidationError(reason)
    if isinstance(item, Order):
        if not order_confirmed:
            raise ValidationError('Delete orders individually with their order ID confirmation.')
        files = [(f.file.storage, f.file.name) for f in item.files.all()]
        item.delete()
        # Never remove media before the database transaction succeeds.
        for storage, path in files:
            transaction.on_commit(lambda storage=storage, path=path: storage.delete(path), robust=True)
    elif isinstance(item, Staff):
        account = item.account
        user = item.user
        item.delete()
        account.delete()
        if user:
            user.delete()
    elif isinstance(item, Account):
        for staff in Staff.objects.filter(account=item):
            user = staff.user
            staff.delete()
            if user:
                user.delete()
        item.delete()
    else:
        item.delete()


def move(item, trashed):
    account = item.account if isinstance(item, Staff) else item if isinstance(item, Account) else None
    if account and trashed and account.orders.exclude(status__in=['delivered', 'cancelled']).exists():
        raise ValidationError('Finish or cancel active orders before moving this account to the recycle bin.')
    item.archived = trashed
    item.save(update_fields=['archived'])
    if isinstance(item, Staff):
        Account.objects.filter(pk=item.account_id).update(archived=trashed)
    if isinstance(item, Account):
        Staff.objects.filter(account=item).update(archived=trashed)
    staff = item if isinstance(item, Staff) else getattr(item, 'staff_profile', None) if isinstance(item, Account) else None
    if staff and staff.user_id:
        staff.user.is_active = not trashed and staff.login_enabled
        staff.user.save(update_fields=['is_active'])


def order_action(operation, data, actor):
    from .access import employee_for
    from .services import record
    from .production import text
    if not actor or not actor.is_active or employee_for(actor):
        raise PermissionDenied('Only owners can delete or restore orders.')
    item = record(Order, data.get('id'))
    if operation == 'restore':
        move(item, False)
        return f'Order restored · {item.number}'
    if operation not in ('trash', 'delete'):
        raise ValidationError('Use Delete order with an order ID confirmation.')
    if str(data.get('confirm_number', '')).strip() != item.number:
        raise ValidationError('Type the exact order ID to confirm.')
    reason = text(data.get('reason'), 'Deletion reason', 300, True)
    if len(reason) < 3:
        raise ValidationError('Enter a deletion reason of at least 3 characters.')
    number = item.number
    if operation == 'delete':
        remove(item, order_confirmed=True)
        return f'Order permanently deleted · {number} · {reason}'
    item.require_active()
    item.deletion_reason = reason
    item.save(update_fields=['deletion_reason'])
    move(item, True)
    return f'Order moved to recycle bin · {number} · {reason}'
