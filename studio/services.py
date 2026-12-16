"""Exact, derived ledger balances. Never persist a calculated running balance."""
import calendar
from datetime import date
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.forms.models import model_to_dict
from django.utils import timezone
from .forms import AccountForm, OrderForm, TransactionForm, EventForm, StaffForm, WorkspaceForm, ProfileForm, PreferenceForm
from .models import Workspace, Account, Order, OrderReference, Transaction, Staff, Event, Activity, OwnerPreference, Notice, AccountCategory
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
    from .daybook import paid
    return paid(order)


def mutate(action, data, actor=None):
    key = data.get('id')
    if str(action).startswith(('transaction.', 'transaction_tag.', 'daybook.')) or action in ('bill.close', 'bill.reopen'):
        from .daybook import mutate as daybook_mutate
        return daybook_mutate(action, data, actor)
    from .production import ACTIONS, mutate as production_mutate
    if str(action).startswith(ACTIONS):
        return production_mutate(action, data, actor)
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
        eligible = [row for row in recycle.items(actor) if row['can_delete'] and row['kind'] != 'order']
        for row in eligible:
            item = record(recycle.MODELS[row['kind']], row['id'])
            from . import audit
            audit.record(row['kind'] + '.delete', {'id': item.pk}, actor, item, 'Permanently deleted · ' + row['name'])
            recycle.remove(item)
        return f'{len(eligible)} records deleted'
    if isinstance(action, str) and '.' in action:
        kind, operation = action.split('.', 1)
        if kind == 'order' and operation in ('trash', 'restore', 'delete', 'archive'):
            return recycle.order_action(operation, data, actor)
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
        if previous:
            previous.require_active()
        if previous and 'assigned_staff' not in data:
            data = {**data, 'assigned_staff': list(previous.assigned_staff.values_list('pk', flat=True))}
        if previous:
            data = {**{field: getattr(previous, field) for field in ('code', 'quantity', 'unit_price', 'status')}, **data}
        else:
            data = {'status': 'confirmed', **data}
        original_customer = previous.customer_id if previous else None
        from .production import active_bill
        posted_bill = active_bill(previous) if previous else None
        form = validate(OrderForm(data, instance=previous))
        item = form.save(commit=False)
        if previous is None:
            item.pricing_mode = 'legacy' if item.quantity is not None and item.unit_price is not None else 'production'
        if posted_bill:
            raise ValidationError('This order is billed. Reverse the bill before editing the order.')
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
            while (Order.objects.filter(code__iexact=code).exclude(pk=item.pk).exists() or
                   OrderReference.objects.filter(number__iexact=code).exists()):
                suffix += 1
                code = f'FL-{item.pk:04d}-{suffix}'
            item.code = code
            item.save(update_fields=['code'])
        form.save_m2m()
        if previous is None:
            from .orders import seed_stages
            seed_stages(item, actor)
        return f'Order saved · {item.number}'
    if action == 'staff.save':
        from .staff_access import save_staff
        return save_staff(data, actor)
    if action == 'settings.save':
        validate(WorkspaceForm(data, instance=Workspace.objects.get(pk=1))).save()
        return 'Workspace settings saved'
    raise ValidationError('Unknown action.')


def snapshot(month=None, user=None):
    from .production import active_bill
    start = period(month)
    today = timezone.localdate()
    workspace, _ = Workspace.objects.get_or_create(pk=1)
    accounts = list(Account.objects.select_related('category').prefetch_related('opening_entries'))
    from .accounts import opening_rows, account_types, type_details
    from .planning import rows as planning_rows
    opening = opening_rows(accounts)
    orders = list(Order.objects.select_related('customer', 'current_stage').prefetch_related('assigned_staff__account', 'stages__definition', 'files', 'cutting_books', 'bills').order_by('-id'))
    references = list(OrderReference.objects.prefetch_related('bills'))
    transactions = list(Transaction.objects.select_related('from_account', 'to_account', 'order', 'order_reference').prefetch_related('revisions'))
    balances = {a.pk: a.opening_balance for a in accounts}
    ledger = {a.pk: [] for a in accounts}
    paid, costs = {}, {}
    sales = {}
    for order in [*orders, *references]:
        if (isinstance(order, OrderReference) or order.posted) and order.total:
            bill = active_bill(order)
            sold_on = bill.date if bill else order.placed_on
            pieces = bill.quantity if bill else order.quantity or 0
            stats = sales.setdefault(order.customer_id, {'pieces': 0, 'monthly': 0, 'orders': 0})
            stats['orders'] += 1
            stats['pieces'] += pieces
            if (sold_on.year, sold_on.month) == (today.year, today.month):
                stats['monthly'] += pieces
            balances[order.customer_id] += order.total
            ledger[order.customer_id].append({'date': (bill.date if bill else order.placed_on).isoformat(), 'sort': (0, order.pk),
                'description': f'{bill.number + " · " if bill else ""}{order.number} · {order.title}', 'amount': order.total, 'kind': 'Bill' if bill else 'Order', 'cash': False, 'actor': bill.created_by if bill else order.updated_by, 'void': False})
    from .models import BillCommission, OrderBill
    journal = []
    for bill in OrderBill.objects.select_related('order__customer', 'order_reference__customer'):
        if bill.void:
            ledger[bill.source.customer_id].append({'date': bill.date.isoformat(), 'sort': (0, bill.pk),
                'description': f'{bill.number} · Reversed · {bill.void_reason}', 'amount': ZERO,
                'kind': 'Bill reversed', 'cash': False, 'actor': bill.updated_by, 'void': True})
        journal.append({'id': 'bill-' + str(bill.pk), 'number': bill.number, 'date': bill.date.isoformat(), 'kind': 'bill',
            'amount': fixed(bill.total), 'category': 'Customer bill', 'from_name': bill.source.customer.name,
            'to_name': 'Non-cash', 'order_number': bill.source.number, 'order': bill.order_id, 'reference': '',
            'account_ids': [bill.source.customer_id], 'non_cash': True, 'void': bill.void, 'void_reason': bill.void_reason, 'actor': bill.created_by})
    for entry in BillCommission.objects.select_related('staff__account', 'bill__order', 'bill__order_reference'):
        if not entry.bill.void:
            balances[entry.staff.account_id] -= entry.amount
        ledger[entry.staff.account_id].append({'date': entry.bill.date.isoformat(), 'sort': (0, entry.pk),
            'description': f'{entry.bill.number} · Commission · {entry.product_name}', 'amount': ZERO if entry.bill.void else -entry.amount,
            'kind': 'Commission reversed' if entry.bill.void else 'Commission', 'cash': False,
            'actor': entry.bill.updated_by, 'void': entry.bill.void})
        journal.append({'id': 'commission-' + str(entry.pk), 'number': entry.bill.number, 'date': entry.bill.date.isoformat(),
            'kind': 'commission', 'amount': fixed(entry.amount), 'category': 'Commission · ' + entry.product_name,
            'from_name': 'Non-cash', 'to_name': entry.staff.account.name, 'order_number': entry.bill.source.number,
            'order': entry.bill.order_id, 'account_ids': [entry.staff.account_id], 'reference': '', 'non_cash': True, 'void': entry.bill.void,
            'void_reason': entry.bill.void_reason, 'actor': entry.bill.created_by})
    from .models import BillAdjustment
    for bill in OrderBill.objects.filter(void=False).select_related('order', 'order_reference'):
        balances[bill.source.customer_id] -= bill.write_off
    for adjustment in BillAdjustment.objects.select_related('bill__order__customer', 'bill__order_reference__customer'):
        bill = adjustment.bill
        amount = ZERO if bill.void else adjustment.amount
        ledger[bill.source.customer_id].append({'date': adjustment.date.isoformat(), 'sort': (2, adjustment.pk),
            'description': f'{bill.number} · {adjustment.kind} · {adjustment.notes}', 'amount': amount,
            'kind': 'Bill adjustment', 'cash': False, 'actor': adjustment.actor, 'void': bill.void})
        journal.append({'id': 'adjustment-' + str(adjustment.pk), 'number': bill.number, 'date': adjustment.date.isoformat(),
            'time': adjustment.time, 'kind': 'adjustment', 'amount': fixed(amount), 'category': adjustment.kind,
            'notes': adjustment.notes, 'from_name': bill.source.customer.name, 'to_name': 'Bill adjustment',
            'account_ids': [bill.source.customer_id], 'order': bill.order_id, 'order_number': bill.source.number,
            'non_cash': True, 'void': bill.void, 'actor': adjustment.actor})
    days = calendar.monthrange(start.year, start.month)[1]
    cash = [{'day': i, 'receipts': ZERO, 'payments': ZERO} for i in range(1, days + 1)]
    for row in transactions:
        for account_id, effect in row.account_effects():
            if not row.void:
                balances[account_id] += effect
            is_credit = row.kind == 'credit'
            other = row.to_account.name if account_id == row.from_account_id else (row.from_account.name if row.from_account_id else 'Credit payable')
            ledger[account_id].append({'date': row.date.isoformat(), 'sort': (1, row.pk),
                'description': f'{row.number} · {row.category} · {other}', 'amount': ZERO if row.void else effect,
                'kind': 'Reversed' if row.void else 'Credit' if is_credit else 'Receipt' if account_id == row.to_account_id else 'Payment',
                'cash': not is_credit, 'actor': row.updated_by if row.void else row.created_by, 'void': row.void})
        if row.void:
            continue
        if row.order_id and (row.kind != 'receipt' or row.affect_from):
            bucket = paid if row.kind == 'receipt' else costs
            bucket[row.order_id] = bucket.get(row.order_id, ZERO) + row.amount
        if row.date.year == start.year and row.date.month == start.month and row.kind in ('receipt', 'payment'):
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
        account_rows.append({**model_to_dict(a), **type_details(a), 'category_name': a.category.name if a.category_id else 'Others', 'balance': fixed(balances[a.pk]), 'ledger': entries,
                             'sales': sales.get(a.pk, {'pieces': 0, 'monthly': 0, 'orders': 0}) if a.kind == 'customer' or a.pk in sales else None})
    from .orders import details
    order_rows = [{**model_to_dict(o, exclude=['assigned_staff']), **details(o), 'number': o.number, 'customer_name': o.customer.name,
                   'assigned_staff': [s.pk for s in o.assigned_staff.all()],
                   'assigned_names': [s.account.name for s in o.assigned_staff.all()],
                   'total': fixed(o.total), 'received': fixed(paid.get(o.pk, ZERO)),
                   'pending': fixed(o.total - paid.get(o.pk, ZERO) - (active_bill(o).write_off if active_bill(o) else ZERO) if o.posted else ZERO),
                   'cost': fixed(costs.get(o.pk, ZERO)),
                   'overdue': not active_bill(o) and o.due_on < today and o.status not in ('draft', 'delivered', 'cancelled')}
                  for o in orders]
    account_map = {a['id']: a for a in account_rows}
    for row in order_rows:
        if row['archived'] or row['production_closed'] or row['status'] in ('draft', 'cancelled', 'delivered'):
            continue
        if row['pricing_mode'] == 'legacy' and row['unit_price'] is not None:
            continue
        account = account_map[row['customer']]
        if account['sales'] is None:
            account['sales'] = {'orders': 0, 'pieces': 0, 'monthly': 0}
        stats = account['sales']
        stats['in_work'] = stats.get('in_work', 0) + row['production']['final']
    receipts = sum((d['receipts'] for d in cash), ZERO)
    payments = sum((d['payments'] for d in cash), ZERO)
    staff_rows = []
    for s in Staff.objects.select_related('account', 'user').order_by('account__name'):
        month_paid = sum((t.amount for t in transactions if not t.void and t.kind == 'payment'
                         and t.to_account_id == s.account_id and t.date.strftime('%Y-%m') == start.strftime('%Y-%m')), ZERO)
        staff_rows.append({**model_to_dict(s), 'name': s.account.name, 'phone': s.account.phone,
                           'email': s.account.email, 'paid': fixed(month_paid), 'balance': fixed(balances[s.account_id]),
                           'username': s.user.username if s.user_id else '', 'has_login': bool(s.user_id)})
    result = {
        'revision': workspace.revision, 'settings': model_to_dict(workspace), 'today': today.isoformat(),
        'month': start.strftime('%Y-%m'), 'accounts': account_rows, 'orders': order_rows, 'staff': staff_rows,
        'journal_entries': journal,
        'transactions': [{**model_to_dict(t), 'revisions': [{'snapshot': r.snapshot, 'actor': r.actor, 'changed_at': r.changed_at} for r in t.revisions.all()], 'number': t.number, 'from_name': t.from_account.name if t.from_account_id else '',
                          'to_name': t.to_account.name, 'order_number': t.order.number if t.order else t.order_reference.number if t.order_reference_id else '',
                          'order_deleted': bool(t.order_reference_id)} for t in transactions],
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
            'receivable': fixed(sum((max(balances[a.pk], ZERO) for a in accounts if a.kind == 'customer' or a.pk in sales or a.pk in {o.customer_id for o in orders if o.posted}), ZERO)),
            'payable': fixed(sum((max(-balances[a.pk], ZERO) for a in accounts if a.kind != 'company'), ZERO)),
            'active_orders': sum(not o.archived and not active_bill(o) and o.status not in ('draft', 'delivered', 'cancelled') for o in orders),
            'cash_flow': [{**d, 'receipts': fixed(d['receipts']), 'payments': fixed(d['payments'])} for d in cash],
        },
    }

    from .daybook import rows as daybook_rows
    from .models import TransactionTag
    result['daybook'] = daybook_rows(result)
    result['transaction_tags'] = list(TransactionTag.objects.values('id', 'name', 'balance_rule'))
    return result
