"""Recycle existing records while protecting the ledger and linked staff accounts."""
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction
from .models import Account, Staff, Event, Notice, Order, OrderReference, DaybookHidden, QuantityChange

MODELS = {'account': Account, 'staff': Staff, 'event': Event, 'notice': Notice, 'order': Order}


def order_blocker(order):
    """Clearing a daybook row does not settle a bill. Always check actual receipts."""
    from .production import active_bill
    from .daybook import paid
    bill = active_bill(order)
    if bill or (order.posted and order.total):
        if paid(order) != (bill.total if bill else order.total):
            return 'Collect the full bill amount before deleting this order.'
        return ''
    if order.cutting_books.exists():
        return 'Delete the cutting book before deleting this order.'
    active = {f'transaction:{pk}' for pk in order.transactions.filter(void=False).values_list('pk', flat=True)}
    if active and DaybookHidden.objects.filter(key__in=active).count() != len(active):
        return 'Clear or reverse the remaining order transactions before deleting.'
    return ''


def retain_postings(order):
    """Detach production links while keeping the original ledger amount, date and sort key."""
    if order.bills.exists() or order.transactions.exists() or (order.posted and order.total):
        ref = OrderReference.objects.create(
            id=order.pk, number=order.number, title=order.title, customer=order.customer,
            placed_on=order.placed_on, total=order.total if order.posted else 0,
            quantity=order.quantity, updated_by=order.updated_by,
        )
        order.bills.update(order=None, order_reference=ref)
        order.transactions.update(order=None, stage=None, cutting_book=None, order_reference=ref)
    QuantityChange.objects.filter(book__order=order).delete()


def deletion_reason(item):
    if not item.archived:
        return 'Move this record to the recycle bin first.'
    if isinstance(item, Order):
        return order_blocker(item)
    account = item.account if isinstance(item, Staff) else item if isinstance(item, Account) else None
    if account:
        staff = item if isinstance(item, Staff) else getattr(account, 'staff_profile', None)
        if staff and staff.commissions.exists():
            return 'Linked commission history. Restore this staff account to use it again.'
        if not account.archived:
            return 'Move the linked account to the recycle bin first.'
        if account.orders.exists() or account.order_references.exists() or account.incoming.exists() or account.outgoing.exists() or account.opening_entries.exists():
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
        retain_postings(item)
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
    if account and trashed and account.orders.exclude(bills__void=False).exclude(status__in=['delivered', 'cancelled']).exists():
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
    blocker = order_blocker(item)
    if blocker:
        raise ValidationError(blocker)
    item.deletion_reason = reason
    item.save(update_fields=['deletion_reason'])
    move(item, True)
    return f'Order moved to recycle bin · {number} · {reason}'
