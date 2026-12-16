"""Owner daybook: immutable posting rules, audited edits and reversible bill closing."""
from datetime import time
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.forms.models import model_to_dict
from django.utils import timezone
from .models import (Account, Order, Transaction, TransactionTag, TransactionRevision,
                     DaybookHidden, OrderReference, OrderBill, BillCommission, BillAdjustment)

ZERO = Decimal('0.00')


def balances():
    values = {a.pk: a.opening_balance for a in Account.objects.all()}
    for order in Order.objects.prefetch_related('bills'):
        if order.posted:
            values[order.customer_id] += order.total
    for ref in OrderReference.objects.all():
        values[ref.customer_id] += ref.total
    for bill in OrderBill.objects.filter(void=False).select_related('order', 'order_reference'):
        values[bill.source.customer_id] -= bill.write_off
    for c in BillCommission.objects.filter(bill__void=False).select_related('staff'):
        values[c.staff.account_id] -= c.amount
    for t in Transaction.objects.filter(void=False):
        for account_id, amount in t.account_effects():
            values[account_id] += amount
    return values


def posting(item):
    current = balances()
    item.posting_balances = {}
    for side, account_id, factor, affected in [('from', item.from_account_id, -1, item.affect_from), ('to', item.to_account_id, -1 if item.kind == 'credit' else 1, item.affect_to)]:
        if account_id is None:
            continue
        before = current[account_id]
        item.posting_balances[side] = {'before': str(before), 'after': str(before + item.amount * factor if affected else before)}


def clock(value):
    if not value:
        return timezone.localtime().time().replace(microsecond=0)
    try:
        result = time.fromisoformat(str(value))
        if result.tzinfo:
            raise ValueError
        return result.replace(microsecond=0)
    except ValueError:
        raise ValidationError('Enter a valid local time.')


def paid(order):
    return sum((t.amount for t in order.transactions.filter(kind='receipt', void=False, affect_from=True)), ZERO)


def bill_remaining(bill):
    return bill.total - bill.write_off - paid(bill.order)


def tag_effects(names):
    if not isinstance(names, list) or len(names) > 20 or any(not isinstance(n, str) for n in names):
        raise ValidationError('Select up to 20 existing tags.')
    tags = list(TransactionTag.objects.filter(name__in=names))
    if len(tags) != len(set(names)):
        raise ValidationError('Select existing tags or add them first.')
    return [t.name for t in tags], not any(t.balance_rule in ('skip-sender', 'skip-both') for t in tags), not any(t.balance_rule in ('skip-receiver', 'skip-both') for t in tags)


def assert_visible(item):
    if item.order_reference_id:
        raise ValidationError('This order was deleted. Its financial history is read-only.')
    if DaybookHidden.objects.filter(key=f'transaction:{item.pk}').exists():
        raise ValidationError('This entry was cleared from the daybook and cannot be changed.')


def mutate(action, data, actor):
    from .services import record, validate
    from .production import text, stamp, active_bill
    from .forms import TransactionForm
    if action.startswith('transaction_tag.'):
        item = record(TransactionTag, data['id']) if data.get('id') else TransactionTag()
        old = item.name
        if action == 'transaction_tag.save':
            item.name = text(data.get('name'), 'Tag name', 40, True)
            if any(c in item.name for c in ',\r\n') or TransactionTag.objects.filter(name__iexact=item.name).exclude(pk=item.pk).exists():
                raise ValidationError('Use a unique tag name without commas or line breaks.')
            item.balance_rule = data.get('balance_rule', 'normal')
            if item.balance_rule not in dict(TransactionTag._meta.get_field('balance_rule').choices):
                raise ValidationError('Choose a valid balance rule.')
            item.save()
            replacement = item.name
        elif action == 'transaction_tag.delete' and item.pk:
            item.delete()
            replacement = None
        else:
            raise ValidationError('Unknown tag action.')
        if old and old != replacement:
            for t in Transaction.objects.all():
                if old in t.tags:
                    t.tags = [replacement if n == old else n for n in t.tags if n != old or replacement]
                    t.save(update_fields=['tags'])
        return 'Tags updated'
    if action == 'daybook.clear':
        keys = data.get('keys')
        if not isinstance(keys, list) or not keys or len(keys) > 5000 or any(not isinstance(k, str) for k in keys):
            raise ValidationError('Select between 1 and 5,000 entries.')
        from .services import snapshot
        allowed = {r['key'] for r in snapshot(user=actor)['daybook']}
        if not set(keys) <= allowed:
            raise ValidationError('Refresh and select visible entries.')
        DaybookHidden.objects.bulk_create([DaybookHidden(key=k, actor=actor.username) for k in set(keys)], ignore_conflicts=True)
        return f'{len(set(keys))} entries cleared · balances unchanged'
    if action in ('bill.close', 'bill.reopen'):
        bill = record(OrderBill, data.get('id'))
        if not bill.order_id:
            raise ValidationError('This bill belongs to a deleted order.')
        bill.order.require_active()
        if bill.void:
            raise ValidationError('A reversed bill cannot be closed.')
        reason = text(data.get('reason'), 'Reason', 500, True)
        amount = ZERO
        if action == 'bill.close':
            if bill.closed:
                raise ValidationError('This bill is already closed.')
            if data.get('write_off') in (True, 'true', 'on', '1'):
                amount = -max(bill_remaining(bill), ZERO)
                bill.write_off -= amount
            bill.closed = True
        else:
            if not bill.closed:
                raise ValidationError('This bill is already open.')
            amount, bill.write_off, bill.closed = bill.write_off, ZERO, False
        stamp(bill, actor)
        BillAdjustment.objects.create(bill=bill, kind='reopen' if action.endswith('reopen') else 'close', amount=amount,
            time=clock(None), notes=reason, actor=actor.username)
        return f'Bill {"reopened" if not bill.closed else "closed"} · {bill.number}'
    if action == 'transaction.save':
        previous = record(Transaction, data['id']) if data.get('id') else None
        original = model_to_dict(previous) if previous else None
        if previous:
            assert_visible(previous)
            if previous.order_id:
                previous.order.require_active()
            if previous.void:
                raise ValidationError('A reversed entry cannot be edited.')
            if str(data.get('order') or '') != str(previous.order_id or ''):
                raise ValidationError('Reverse this transaction to change its linked order.')
            # Exclude the previous posting while validating the replacement and its balance preview.
            previous.void = True
            previous.save(update_fields=['void'])
        form = validate(TransactionForm(data, instance=previous))
        item = form.save(commit=False)
        item.void = False
        item.time = clock(data.get('time'))
        item.tags, item.affect_from, item.affect_to = tag_effects(data.get('tags', []))
        # Existing postings retain their balance rules unless the tag selection changes.
        if original and original['kind'] != 'credit' and item.kind != 'credit' and set(original['tags']) == set(item.tags):
            item.affect_from, item.affect_to = original['affect_from'], original['affect_to']
        if item.kind == 'credit':
            if not item.affect_from or not item.affect_to:
                raise ValidationError('Credit always records the payable. Use tags with normal balance rules.')
            item.affect_from, item.affect_to = False, True
        if original and 'reference' not in data:
            item.reference = original['reference']
        if item.stage_id and (item.kind not in ('payment', 'credit') or item.kind == 'payment' and not item.affect_from or not item.affect_to):
            raise ValidationError('Stage expenses must remain cash payments or credit payables.')
        if item.order_id and active_bill(item.order) and (item.kind != 'receipt' or original and original['kind'] != 'receipt'):
            raise ValidationError('Billed orders only accept customer receipts.')
        if item.order_id and item.kind == 'receipt':
            bill = active_bill(item.order)
            if not item.affect_from or not item.affect_to:
                raise ValidationError('Bill receipts must update both account balances.')
            if bill and bill.closed:
                raise ValidationError('Reopen the bill before recording or editing a receipt.')
            remaining = item.order.total - (bill.write_off if bill else ZERO) - paid(item.order)
            if item.amount > remaining:
                raise ValidationError('This receipt exceeds the order’s outstanding balance.')
            if item.order.pricing_mode == 'production' and (not bill or item.date < bill.date):
                raise ValidationError('Apply the bill first; its receipts cannot predate billing.')
        posting(item)
        if original:
            import json
            from django.core.serializers.json import DjangoJSONEncoder
            TransactionRevision.objects.create(transaction=previous, snapshot=json.loads(json.dumps(original, cls=DjangoJSONEncoder)), actor=actor.username)
        stamp(item, actor)
        return f'{item.get_kind_display()} saved · {item.number}'
    if action == 'transaction.void':
        item = record(Transaction, data.get('id'))
        if item.order_id:
            item.order.require_active()
        assert_visible(item)
        reason = text(data.get('reason'), 'Reason', 240, True)
        if len(reason) < 3 or item.void:
            raise ValidationError('Use a reason of at least 3 characters for an active transaction.')
        if item.order_id and item.kind == 'receipt':
            bill = active_bill(item.order)
            if bill and bill.closed:
                raise ValidationError('Reopen the bill before reversing its receipt.')
        item.void, item.void_reason = True, reason
        stamp(item, actor)
        return f'Transaction reversed · {item.number} · {reason}'
    raise ValidationError('Unknown daybook action.')


def rows(state):
    hidden = set(DaybookHidden.objects.values_list('key', flat=True))
    result = []
    for t in state['transactions']:
        result.append({**t, 'key': f'transaction:{t["id"]}', 'actor': t['created_by'], 'non_cash': t['kind'] == 'credit',
                       'url': f'#transactions/{t["id"]}', 'account_ids': [i for i in (t['from_account'], t['to_account']) if i]})
    for o in state['opening_entries']:
        result.append({**o, 'key': 'opening:' + str(o['id']), 'number': 'OB-' + str(o['id']), 'kind': 'opening',
            'category': o['description'], 'from_name': o['account_name'], 'to_name': 'Opening balance',
            'non_cash': True, 'void': False, 'url': f'#accounts/{o["account"]}', 'account_ids': [o['account']]})
    for j in state['journal_entries']:
        account_ids = j.get('account_ids', [])
        result.append({**j, 'key': j['id'].replace('-', ':', 1), 'url': f'#orders/{j["order"]}' if j['order'] else f'#accounts/{account_ids[0]}', 'account_ids': account_ids})
    return sorted([r for r in result if r['key'] not in hidden], key=lambda r: (str(r['date']), str(r.get('time') or ''), r['key']), reverse=True)


def filtered(rows, params):
    def match(r):
        day, at = str(r['date']), str(r.get('time') or '00:00')[:5]
        term = params.get('q', '').strip().casefold()
        return (not params.get('month') or day.startswith(params['month'])) and \
            (not params.get('from') or day >= params['from']) and (not params.get('to') or day <= params['to']) and \
            (not params.get('time_from') or at >= params['time_from']) and (not params.get('time_to') or at <= params['time_to']) and \
            (not params.get('kind') or r['kind'] == params['kind']) and \
            (not params.get('status') or bool(r.get('void')) == (params['status'] == 'void')) and \
            (not params.get('account') or params['account'] in [str(a) for a in r['account_ids']]) and \
            (not params.get('tag') or params['tag'] in r.get('tags', [])) and \
            (not term or term in ' '.join(str(r.get(k, '')) for k in ['number','from_name','to_name','category','notes','reference','actor','order_number']).casefold())
    return [r for r in rows if match(r)]
