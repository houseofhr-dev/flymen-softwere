"""Exact, derived ledger balances. Never persist a calculated running balance."""
import calendar
from datetime import date
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.forms.models import model_to_dict
from django.utils import timezone
from .forms import AccountForm, OrderForm, TransactionForm, EventForm, StaffForm, WorkspaceForm, ProfileForm, PreferenceForm
from .models import Workspace, Account, Order, Transaction, Staff, Event, Activity, OwnerPreference, Notice, AccountCategory
from . import recycle, owners, preferences
from .access import require_admin

ZERO = Decimal('0.00')


def fixed(value):
    return format(value, '.2f')


def period(value=None):
    try:
        result = date.fromisoformat((value or timezone.localdate().strftime('%Y-%m')) + '-01')
        if not 1900 <= result.year <= 9998:
            raise ValueError
        return result
    except (ValueError, TypeError):
        raise ValidationError('Choose a valid month between 1900 and 9998.')


def record(model, pk):
    try:
        return model.objects.get(pk=pk)
    except (model.DoesNotExist, ValueError, TypeError):
        raise ValidationError('This record no longer exists. Refresh and try again.')


def validate(form):
    if not form.is_valid():
        raise ValidationError({key: list(errors) for key, errors in form.errors.items()})
    return form


def order_paid(order):
    return sum((row.amount for row in order.transactions.filter(kind='receipt', void=False)), ZERO)


def mutate(action, data, actor=None):
    key = data.get('id')
    if str(action).startswith(('stage.', 'order_stage.', 'order_file.')):
        from .orders import mutate as order_mutate
        return order_mutate(action, data, actor)
    if str(action).startswith(('event.', 'notice.')):
        from .planning import mutate as planning_mutate
        return planning_mutate(action, data, actor)
    if str(action).startswith('category.'):
        from .accounts import category_mutate
        return category_mutate(action, data)
    if action in ('owner.save', 'owner.delete'):
        return owners.mutate(action, data, actor)
    if action == 'preferences.save':
        if actor is None:
            raise ValidationError('Sign in to change appearance.')
        instance = OwnerPreference.objects.filter(user=actor).first() or OwnerPreference(user=actor)
        validate(PreferenceForm(data, instance=instance)).save()
        return 'Appearance saved'
    if action == 'profile.save':
        if actor is None:
            raise ValidationError('Sign in to edit your profile.')
        form = validate(ProfileForm(data, instance=actor))
        user = form.save(commit=False)
        user.save(update_fields=['first_name', 'last_name', 'username', 'email'])
        return 'Profile saved'
    if action == 'activity.clear':
        Activity.objects.all().delete()
        return 'Activity cleared'
    if action == 'activity.delete':
        record(Activity, key).delete()
        return 'Activity deleted'
    if action == 'bin.empty':
        eligible = [row for row in recycle.items(actor) if row['can_delete']]
        for row in eligible:
            item = record(recycle.MODELS[row['kind']], row['id'])
            from . import audit
            audit.record(row['kind'] + '.delete', {'id': item.pk}, actor, item, 'Permanently deleted · ' + row['name'])
            recycle.remove(item)
        return f'{len(eligible)} records deleted'
    if isinstance(action, str) and '.' in action:
        kind, operation = action.split('.', 1)
        if kind in recycle.MODELS and operation in ('trash', 'restore', 'delete', 'archive'):
            item = record(recycle.MODELS[kind], key)
            if isinstance(item, Staff) or isinstance(item, Account) and hasattr(item, 'staff_profile'):
                require_admin(actor)
            if isinstance(item, Event) and item.owner_id:
                raise ValidationError('This event is private to its staff member.')
            if operation == 'delete':
                recycle.remove(item)
                return f'{kind.capitalize()} permanently deleted'
            # Keep legacy requests compatible; new UI uses explicit trash/restore actions.
            trashed = not item.archived if operation == 'archive' else operation == 'trash'
            recycle.move(item, trashed)
            return f'{kind.capitalize()} {"moved to recycle bin" if trashed else "restored"}'
    if action == 'account.save':
        from .accounts import save_account
        return save_account(data, actor)
    if action == 'order.save':
        previous = record(Order, key) if key else None
        if previous and 'assigned_staff' not in data:
            data = {**data, 'assigned_staff': list(previous.assigned_staff.values_list('pk', flat=True))}
        if previous:
            data = {**{field: getattr(previous, field) for field in ('code', 'quantity', 'unit_price', 'status')}, **data}
        else:
            data = {'status': 'confirmed', **data}
        original_customer = previous.customer_id if previous else None
        form = validate(OrderForm(data, instance=previous))
        item = form.save(commit=False)
        if previous:
            paid = order_paid(previous)
            if previous.transactions.filter(void=False).exists() and (item.customer_id != original_customer or not item.posted):
                raise ValidationError('Reverse linked transactions before changing the customer, cancelling, or returning to draft.')
            if paid > item.total:
                raise ValidationError('The order value cannot be lower than its receipts. Reverse the relevant receipt first.')
            if previous.transactions.filter(void=False, date__lt=item.placed_on).exists():
                raise ValidationError('The order date cannot be after an existing transaction.')
        item.save()
        if not item.code:
            code = f'FL-{item.pk:04d}'
            suffix = 0
            while Order.objects.filter(code__iexact=code).exclude(pk=item.pk).exists():
                suffix += 1
                code = f'FL-{item.pk:04d}-{suffix}'
            item.code = code
            item.save(update_fields=['code'])
        form.save_m2m()
        if previous is None:
            from .orders import seed_stages
            seed_stages(item, actor)
        return f'Order saved · {item.number}'
    if action == 'transaction.save':
        if key:
            raise ValidationError('Reverse a saved transaction and create a replacement to keep its history.')
        form = validate(TransactionForm(data))
        item = form.save(commit=False)
        if item.order and item.kind == 'receipt' and item.amount > item.order.total - order_paid(item.order):
            raise ValidationError('This receipt exceeds the order’s outstanding balance.')
        item.save()
        return f'{item.get_kind_display()} saved · {item.number}'
    if action == 'transaction.void':
        item = record(Transaction, key)
        reason = str(data.get('reason', '')).strip()
        if not 3 <= len(reason) <= 240:
            raise ValidationError('Add a reason between 3 and 240 characters.')
        if item.void:
            raise ValidationError('This transaction has already been reversed.')
        item.void, item.void_reason = True, reason
        item.save(update_fields=['void', 'void_reason'])
        return f'Transaction reversed · {item.number} · {reason}'
    if action == 'staff.save':
        from .staff_access import save_staff
        return save_staff(data, actor)
    if action == 'settings.save':
        validate(WorkspaceForm(data, instance=Workspace.objects.get(pk=1))).save()
        return 'Workspace settings saved'
    raise ValidationError('Unknown action.')


def snapshot(month=None, user=None):
    start = period(month)
    today = timezone.localdate()
    workspace, _ = Workspace.objects.get_or_create(pk=1)
    accounts = list(Account.objects.select_related('category').prefetch_related('opening_entries'))
    from .accounts import opening_rows, account_types, type_details
    from .planning import rows as planning_rows
    opening = opening_rows(accounts)
    orders = list(Order.objects.select_related('customer', 'current_stage').prefetch_related('assigned_staff__account', 'stages__definition', 'files').order_by('-id'))
    transactions = list(Transaction.objects.select_related('from_account', 'to_account', 'order'))
    balances = {a.pk: a.opening_balance for a in accounts}
    ledger = {a.pk: [] for a in accounts}
    paid, costs = {}, {}
    for order in orders:
        if order.posted and order.total:
            balances[order.customer_id] += order.total
            ledger[order.customer_id].append({'date': order.placed_on.isoformat(), 'sort': (0, order.pk),
                'description': f'{order.number} · {order.title}', 'amount': order.total, 'kind': 'Order', 'cash': False, 'actor': order.updated_by, 'void': False})
    days = calendar.monthrange(start.year, start.month)[1]
    cash = [{'day': i, 'receipts': ZERO, 'payments': ZERO} for i in range(1, days + 1)]
    for row in transactions:
        if row.void:
            for account_id in (row.from_account_id, row.to_account_id):
                ledger[account_id].append({'date': row.date.isoformat(), 'sort': (1, row.pk), 'description': f'{row.number} · {row.category}', 'amount': ZERO, 'kind': 'Reversed', 'cash': True, 'actor': row.updated_by, 'void': True})
            continue
        balances[row.from_account_id] -= row.amount
        balances[row.to_account_id] += row.amount
        for account_id, factor in ((row.from_account_id, -1), (row.to_account_id, 1)):
            ledger[account_id].append({'date': row.date.isoformat(), 'sort': (1, row.pk),
                'description': f'{row.number} · {row.category} · ' + (row.to_account.name if factor == -1 else row.from_account.name), 'amount': row.amount * factor, 'kind': 'Receipt' if factor == 1 else 'Payment', 'cash': True, 'actor': row.created_by, 'void': False})
        if row.order_id:
            bucket = paid if row.kind == 'receipt' else costs
            bucket[row.order_id] = bucket.get(row.order_id, ZERO) + row.amount
        if row.date.year == start.year and row.date.month == start.month and row.kind != 'transfer':
            cash[row.date.day - 1]['receipts' if row.kind == 'receipt' else 'payments'] += row.amount
    account_rows = []
    for a in accounts:
        running = ZERO
        entries = []
        for opening_row in opening:
            if opening_row['account'] == a.pk:
                ledger[a.pk].append({'date': opening_row['date'], 'sort': (-1, int(opening_row['id']) if opening_row['id'].isdigit() else 0), 'description': opening_row['description'], 'amount': Decimal(opening_row['amount']), 'kind': 'Opening balance' if opening_row['before'] == '0.00' else 'Balance correction', 'cash': False, 'actor': opening_row['actor'], 'void': False})
        for row in sorted(ledger[a.pk], key=lambda r: (r['date'], r['sort'])):
            running += row['amount']
            entries.append({**{k: v for k, v in row.items() if k != 'sort'}, 'amount': fixed(row['amount']), 'balance': fixed(running), 'receipt': fixed(max(row['amount'], ZERO)), 'payment': fixed(max(-row['amount'], ZERO))})
        account_rows.append({**model_to_dict(a), **type_details(a), 'category_name': a.category.name if a.category_id else 'Others', 'balance': fixed(balances[a.pk]), 'ledger': entries})
    from .orders import details, catalogue
    order_rows = [{**model_to_dict(o, exclude=['assigned_staff']), **details(o), 'number': o.number, 'customer_name': o.customer.name,
                   'assigned_staff': [s.pk for s in o.assigned_staff.all()],
                   'assigned_names': [s.account.name for s in o.assigned_staff.all()],
                   'total': fixed(o.total), 'received': fixed(paid.get(o.pk, ZERO)),
                   'pending': fixed(o.total - paid.get(o.pk, ZERO) if o.posted else ZERO),
                   'cost': fixed(costs.get(o.pk, ZERO)),
                   'overdue': o.due_on < today and o.status not in ('draft', 'delivered', 'cancelled')}
                  for o in orders]
    receipts = sum((d['receipts'] for d in cash), ZERO)
    payments = sum((d['payments'] for d in cash), ZERO)
    staff_rows = []
    for s in Staff.objects.select_related('account', 'user').order_by('account__name'):
        month_paid = sum((t.amount for t in transactions if not t.void and t.kind == 'payment'
                         and t.to_account_id == s.account_id and t.date.strftime('%Y-%m') == start.strftime('%Y-%m')), ZERO)
        staff_rows.append({**model_to_dict(s), 'name': s.account.name, 'phone': s.account.phone,
                           'email': s.account.email, 'paid': fixed(month_paid), 'balance': fixed(balances[s.account_id]),
                           'username': s.user.username if s.user_id else '', 'has_login': bool(s.user_id)})
    return {
        'revision': workspace.revision, 'settings': model_to_dict(workspace), 'today': today.isoformat(),
        'month': start.strftime('%Y-%m'), 'accounts': account_rows, 'orders': order_rows, 'stage_catalogue': catalogue(), 'staff': staff_rows,
        'transactions': [{**model_to_dict(t), 'number': t.number, 'from_name': t.from_account.name,
                          'to_name': t.to_account.name, 'order_number': t.order.number if t.order else ''} for t in transactions],
        'events': planning_rows(Event, user), 'notices': planning_rows(Notice, user),
        'categories': list(AccountCategory.objects.values('id', 'name')), 'account_types': account_types(), 'opening_entries': opening,
        'recycle_bin': recycle.items(user),
        'profile': {'id': user.pk, 'is_superuser': user.is_superuser, 'username': user.username, 'first_name': user.first_name, 'last_name': user.last_name,
                    'email': user.email, 'joined': user.date_joined.date().isoformat()} if user else None,
        'owners': owners.listing(user),
        'preferences': preferences.for_user(user),
        'activity': list(Activity.objects.values('id', 'description', 'actor', 'created_at')[:100]),
        'activity_count': Activity.objects.count(),
        'summary': {
            'balance': fixed(sum((balances[a.pk] for a in accounts if a.kind == 'company'), ZERO)),
            'receipts': fixed(receipts), 'payments': fixed(payments), 'net': fixed(receipts - payments),
            'receivable': fixed(sum((max(balances[a.pk], ZERO) for a in accounts if a.kind == 'customer' or a.pk in {o.customer_id for o in orders if o.posted}), ZERO)),
            'payable': fixed(sum((max(-balances[a.pk], ZERO) for a in accounts if a.kind != 'company'), ZERO)),
            'active_orders': sum(o.status not in ('draft', 'delivered', 'cancelled') for o in orders),
            'cash_flow': [{**d, 'receipts': fixed(d['receipts']), 'payments': fixed(d['payments'])} for d in cash],
        },
    }
