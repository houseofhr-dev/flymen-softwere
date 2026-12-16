"""Categories and non-cash opening-balance history, kept separate from cash transactions."""
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.utils import timezone
from .models import Account, AccountCategory, OpeningEntry
from .forms import AccountForm

BUILTIN_TYPES = {'company': 'Cash & bank', 'customer': 'Customer', 'supplier': 'Supplier', 'staff': 'Staff', 'other': 'Others'}


def account_types():
    return [{'id': 'kind:' + kind, 'name': name, 'builtin': True} for kind, name in BUILTIN_TYPES.items()] + [
        {'id': 'category:' + str(row.pk), 'name': row.name, 'builtin': False, 'category_id': row.pk}
        for row in AccountCategory.objects.all()]


def type_details(account):
    return {'type_key': 'category:' + str(account.category_id) if account.category_id else 'kind:' + account.kind,
            'type_name': account.category.name if account.category_id else BUILTIN_TYPES[account.kind]}


def category_mutate(action, data):
    from .services import record
    item = record(AccountCategory, data.get('id')) if data.get('id') else AccountCategory()
    if action == 'category.delete':
        if not item.pk:
            raise ValidationError('Choose a type.')
        name = item.name
        item.delete()
        return f'Type deleted · {name}'
    if action != 'category.save':
        raise ValidationError('Unknown type action.')
    name = str(data.get('name', '')).strip()
    if not name or len(name) > 60:
        raise ValidationError('Enter a type name of up to 60 characters.')
    if name.casefold() in {label.casefold() for label in BUILTIN_TYPES.values()} or AccountCategory.objects.filter(name__iexact=name).exclude(pk=item.pk).exists():
        raise ValidationError('This type already exists.')
    item.name = name
    item.full_clean()
    item.save()
    return f'Type saved · {name}'


def save_account(data, actor):
    from .services import record, validate
    previous = record(Account, data['id']) if data.get('id') else None
    before = previous.opening_balance if previous else Decimal('0')
    if 'account_type' in data:
        choice = str(data['account_type'])
        if choice.startswith('category:'):
            category = record(AccountCategory, choice.partition(':')[2])
            # A custom type is a label; changing it never reclassifies existing money.
            data = {**data, 'category': category.pk, 'kind': previous.kind if previous else 'other'}
        elif choice.startswith('kind:') and choice.partition(':')[2] in BUILTIN_TYPES:
            data = {**data, 'category': '', 'kind': choice.partition(':')[2]}
        else:
            raise ValidationError('Select an existing type or add one.')
    if previous:
        if previous.archived:
            raise ValidationError('Restore this account first.')
        if (previous.orders.exists() or previous.order_references.exists() or previous.incoming.exists()
                or previous.outgoing.exists() or hasattr(previous, 'staff_profile')) and data.get('kind') != previous.kind:
            raise ValidationError('The type of an account with history cannot be changed.')
        # Preserve fields omitted by older clients.
        data = {**{f: getattr(previous, f + '_id' if f == 'category' else f) for f in ('category', 'opening_description', 'pin_code', 'locality', 'district', 'state', 'address')}, **data}
    form = validate(AccountForm(data, instance=previous))
    item = form.save(commit=False)
    changed = before != item.opening_balance
    if item.kind == 'staff' and not previous:
        raise ValidationError('Create staff from the Staff section to include their account and login.')
    reason = str(data.get('balance_reason', '')).strip()
    if item.opening_balance and not item.opening_description.strip():
        raise ValidationError('Describe this opening balance.')
    if previous and changed and not 3 <= len(reason) <= 500:
        raise ValidationError('Add a reason for changing the opening balance (3–500 characters).')
    item.save()
    if changed:
        if previous and before and not item.opening_entries.exists():
            OpeningEntry.objects.create(account=item, date=timezone.localdate(item.created_at), amount=before,
                before=0, after=before, description='Previous opening balance', actor='Earlier record')
        OpeningEntry.objects.create(account=item, amount=item.opening_balance-before, before=before,
            after=item.opening_balance, description=reason if previous else item.opening_description,
            actor=actor.username if actor else '')
    return f'Account saved · {item.name}'


def opening_rows(accounts):
    rows = []
    for account in accounts:
        entries = list(account.opening_entries.all())
        if not entries and account.opening_balance:
            rows.append({'id': f'legacy-{account.pk}', 'account': account.pk, 'account_name': account.name,
                'date': timezone.localdate(account.created_at).isoformat(), 'amount': format(account.opening_balance, '.2f'),
                'before': '0.00', 'after': format(account.opening_balance, '.2f'),
                'description': account.opening_description or 'Opening balance', 'actor': account.created_by or 'Earlier record'})
        for entry in entries:
            rows.append({'id': str(entry.pk), 'account': account.pk, 'account_name': account.name,
                'date': entry.date.isoformat(), 'amount': format(entry.amount, '.2f'),
                'before': format(entry.before, '.2f'), 'after': format(entry.after, '.2f'),
                'description': entry.description, 'actor': entry.actor or 'Earlier record'})
    return sorted(rows, key=lambda row: (row['date'], row['id']), reverse=True)
