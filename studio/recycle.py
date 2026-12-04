"""Recycle existing records while protecting the ledger and linked staff accounts."""
from django.core.exceptions import ValidationError
from .models import Account, Staff, Event, Notice

MODELS = {'account': Account, 'staff': Staff, 'event': Event, 'notice': Notice}


def deletion_reason(item):
    if not item.archived:
        return 'Move this record to the recycle bin first.'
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
    return rows


def remove(item):
    reason = deletion_reason(item)
    if reason:
        raise ValidationError(reason)
    if isinstance(item, Staff):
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
