"""Production quantities, actual stage payments, exact costing and applied bills."""
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, ROUND_DOWN
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone
from .access import employee_for
from .models import (Order, OrderStage, CuttingBook, QuantityChange, Transaction,
                     Account, Staff, OrderBill, BillCommission, RecordChange, FabricColor)

ZERO = Decimal('0.00')
CENT = Decimal('.01')
OWNER_STAGES = {'costing', 'billing'}
SPECIAL = {'cutting', *OWNER_STAGES}
ACTIONS = ('cutting.', 'quantity.', 'stage_expense.', 'costing.', 'bill.', 'production_stage.', 'fabric_color.')


def money(value):
    return format(value.quantize(CENT, rounding=ROUND_HALF_UP), '.2f')


def decimal(value, places=2, maximum='999999999999.99'):
    try:
        number = Decimal(str(value or '0'))
        quantum = Decimal(1).scaleb(-places)
        if not number.is_finite() or number < 0 or number > Decimal(maximum) or number != number.quantize(quantum):
            raise ValueError
        return number.quantize(quantum)
    except (InvalidOperation, ValueError, TypeError):
        raise ValidationError(f'Use a non-negative amount with at most {places} decimal places.')


def integer(value, minimum=0, maximum=1000000):
    try:
        if isinstance(value, bool) or str(int(value)) != str(value).strip():
            raise ValueError
        result = int(value)
        if not minimum <= result <= maximum:
            raise ValueError
        return result
    except (ValueError, TypeError, OverflowError):
        raise ValidationError(f'Use a whole number between {minimum} and {maximum}.')


def text(value, label, limit=500, required=False):
    result = str(value or '').strip()
    if len(result) > limit or required and not result:
        raise ValidationError(f'{label} is required and must fit within {limit} characters.' if required else f'{label} must fit within {limit} characters.')
    return result


def checked_order(order, actor, owner_only=False, writable=True):
    staff = employee_for(actor)
    if staff and (order.archived or owner_only or staff.archived or not staff.login_enabled or not actor.is_active or
                  not order.assigned_staff.filter(pk=staff.pk).exists() or order.status in ('draft', 'cancelled')):
        raise PermissionDenied('This action is unavailable for this staff login or order.')
    if writable:
        order.require_active()
        editable_pricing(order)
    if writable and order.status in ('draft', 'cancelled', 'delivered'):
        raise ValidationError('Reopen or confirm the order before changing production.')
    return order


def active_bill(order):
    return next((b for b in order.bills.all() if not b.void), None)


def checked_stage(stage, actor):
    return checked_order(stage.order, actor, owner_only=stage.code in OWNER_STAGES)


def order_status_label(order, staff):
    if staff and order.status in OWNER_STAGES:
        return 'In production'
    return order.get_status_display()


def editable_pricing(order):
    if active_bill(order):
        raise ValidationError('Production is closed. Reverse the applied bill before changing this order.')


def stamp(item, actor):
    if not item.pk:
        item.created_by = actor.username
    item.updated_by, item.updated_at = actor.username, timezone.now()
    item.save()


def log(order, actor, action, message):
    from .orders import change_log
    change_log(order, actor, action, message)
    return message


def expected(book):
    return sum(sum(row['quantities'].values()) for row in book.rows)


def quantity_state(order, books=None, stages=None, changes=None):
    books = list(books if books is not None else order.cutting_books.all())
    stages = list(stages if stages is not None else order.stages.all())
    changes = list(changes if changes is not None else QuantityChange.objects.filter(book__order=order))
    per_book = {}
    stage_totals = {s.pk: {'before': 0, 'change': 0, 'after': 0} for s in stages}
    for book in books:
        start = count = expected(book)
        timeline = []
        for stage in stages:
            delta = sum(c.delta for c in changes if c.book_id == book.pk and c.stage_id == stage.pk and not c.void)
            before, count = count, count + delta
            if count < 0 or count > 1000000:
                raise ValidationError(f'{book.name}: a stage would have fewer than zero or more than 1,000,000 pieces.')
            timeline.append({'stage': stage.pk, 'before': before, 'change': delta, 'after': count})
            for key, value in [('before', before), ('change', delta), ('after', count)]:
                stage_totals[stage.pk][key] += value
        per_book[book.pk] = {'expected': start, 'final': count, 'change': count - start, 'timeline': timeline}
    return {'books': per_book, 'stages': stage_totals,
            'expected': sum(v['expected'] for v in per_book.values()),
            'final': sum(v['final'] for v in per_book.values())}


def pricing(order):
    books = list(order.cutting_books.all())
    quantities = quantity_state(order, books)
    payments = list(order.transactions.filter(kind__in=['payment', 'credit'], void=False, include_in_cost=True))
    total_cost = sum((p.amount for p in payments), ZERO)
    common = sum((p.amount for p in payments if not p.cutting_book_id), ZERO)
    total_quantity = quantities['final']
    lines, errors, remainder = [], [], common
    extras_total = commission_total = ZERO
    if not books or total_quantity <= 0:
        errors.append('Add cutting quantities before calculating a bill.')
    commission_rates = {
        b.pk: order.costing_commissions if order.costing_commissions is not None else b.commissions
        for b in books
    }
    recipient_ids = {row['staff'] for rates in commission_rates.values() for row in rates}
    recipients = Staff.objects.select_related('account').in_bulk(recipient_ids)
    positive = [b.pk for b in books if quantities['books'][b.pk]['final'] > 0]
    for book in books:
        count = quantities['books'][book.pk]['final']
        direct = sum((p.amount for p in payments if p.cutting_book_id == book.pk), ZERO)
        share = ZERO
        if count and total_quantity:
            share = remainder if book.pk == positive[-1] else (common * count / total_quantity).quantize(CENT, rounding=ROUND_DOWN)
            remainder -= share
        cost = direct + share
        additions = []
        for entry in (order.costing_extras if order.costing_extras is not None else book.extras):
            rate = Decimal(entry['amount'])
            amount = rate * count if entry['mode'] == 'per_piece' else cost * rate / 100 if entry['mode'] == 'percent' else rate
            amount = amount.quantize(CENT, rounding=ROUND_HALF_UP)
            additions.append({**entry, 'total': money(amount)})
        commission_rows = []
        for row in commission_rates[book.pk]:
            staff = recipients.get(row['staff'])
            if not staff or staff.archived or staff.account.archived:
                errors.append(f'{book.name}: select an active commission recipient.')
                continue
            commission_rows.append({'staff': staff.pk, 'name': staff.account.name, 'account': staff.account_id,
                                    'rate': row['rate'], 'amount': money(Decimal(row['rate']) * count)})
        extras = sum((Decimal(e['total']) for e in additions), ZERO)
        commission = sum((Decimal(c['amount']) for c in commission_rows), ZERO)
        extras_total += extras
        commission_total += commission
        lines.append({'id': book.pk, 'name': book.name, **quantities['books'][book.pk],
                      'direct_cost': money(direct), 'shared_cost': money(share), 'cost': money(cost),
                      'unit_cost': format(cost / count if count else ZERO, '.4f'), 'extras': additions,
                      'commissions': commission_rows, 'commission_total': money(commission)})
    # Product allocations explain costs, but every finished piece sells at one order rate.
    calculated = total_cost + extras_total + commission_total if total_quantity else ZERO
    calculated_rate = calculated / total_quantity if total_quantity else ZERO
    override = order.selling_price_override
    total = calculated if override is None else override * total_quantity
    rate = format(calculated_rate if override is None else override, '.4f')
    # Round cumulative shares, never the displayed rate. Even a repeating decimal
    # reconciles exactly to the selected expenses, profit and commissions.
    pieces, allocated = 0, ZERO
    for line in lines:
        pieces += line['final']
        subtotal = (total * pieces / total_quantity).quantize(CENT, rounding=ROUND_HALF_UP) if total_quantity else ZERO
        line.update(rate=rate, amount=money(subtotal - allocated))
        allocated = subtotal
    if total_quantity and (total <= 0 or total > Decimal('999999999999.99')):
        errors.append('The bill total must be positive and below ₹1 trillion.')
    return {'lines': lines, 'expense_total': money(total_cost), 'quantity': total_quantity, 'rate': rate,
            'calculated_rate': format(calculated_rate, '.4f'), 'calculated_total': money(calculated),
            'manual_rate': money(override) if override is not None else None,
            'price_adjustment': money(total - calculated),
            'total': money(total), 'errors': errors, 'expense_ids': [p.pk for p in payments],
            'extras_total': money(extras_total), 'commission_total': money(commission_total)}


def payment_options():
    # Staff receive names/IDs needed to record payments, never balances or contact data.
    rows = list(Account.objects.filter(archived=False).values('id', 'name', 'kind'))
    return {'sources': [{'id': a['id'], 'name': a['name']} for a in rows],
            'recipients': [{'id': a['id'], 'name': a['name']} for a in rows],
            'credit_recipients': [{'id': a['id'], 'name': a['name']} for a in rows if a['kind'] != 'company']}


def details(order, staff=False):
    from .fabric_colors import serialize as fabric_data
    palette = {c.pk: fabric_data(c) for c in FabricColor.objects.prefetch_related('photos')}
    books, stages = list(order.cutting_books.prefetch_related('colors')), list(order.stages.all())
    changes = list(QuantityChange.objects.filter(book__order=order).order_by('id'))
    quantities = quantity_state(order, books, stages, changes)
    payments = list(order.transactions.filter(kind__in=['payment', 'credit']).select_related('from_account', 'to_account', 'stage'))
    expense_rows = payments
    bill = active_bill(order)
    if staff:
        # Keep actual production counts even if an owner adjusted quantities
        # at a private stage. Hide that stage and its history from the response.
        stages = [s for s in stages if s.code not in OWNER_STAGES]
        visible = {s.pk for s in stages}
        changes = [c for c in changes if c.stage_id in visible]
        expense_rows = [p for p in payments if p.stage_id in visible]
        quantities['stages'] = {k: v for k, v in quantities['stages'].items() if k in visible}
        for product in quantities['books'].values():
            product.pop('timeline')
    done = sum(s.state == 'done' for s in stages)
    days = (order.due_on - timezone.localdate()).days
    production = {
        'days_left': days, 'done_count': done, 'stage_count': len(stages),
        'progress': 100 if bill else done * 100 // len(stages) if stages else 0,
        'quantities_locked': bool(bill),
        'expected': quantities['expected'], 'final': quantities['final'],
        'stage_quantities': quantities['stages'],
        'colors': list(palette.values()),
        'books': [{'colors': [palette[c.pk] for c in b.colors.all()], 'id': b.pk, 'name': b.name, 'sizes': b.sizes, 'rows': b.rows,
                   'weight_override': str(b.weight_override) if b.weight_override is not None else '',
                   'weight_reason': b.weight_reason,
                   'row_weight': format(sum((Decimal(r['weight']) for r in b.rows), ZERO), '.3f'),
                   'total_weight': format(b.weight_override if b.weight_override is not None else sum((Decimal(r['weight']) for r in b.rows), ZERO), '.3f'),
                   'notes': b.notes, **quantities['books'][b.pk],
                   **({'extras': b.extras, 'commissions': b.commissions} if not staff else {}),
                   'updated_by': b.updated_by} for b in books],
        'changes': [{'id': c.pk, 'book': c.book_id, 'stage': c.stage_id, 'delta': c.delta, 'reason': c.reason,
                     'void': c.void, 'void_reason': c.void_reason, 'actor': c.created_by, 'date': c.created_at} for c in changes],
        'expenses': [{'id': p.pk, 'number': p.number, 'stage': p.stage_id, 'product': p.cutting_book_id,
                      'stage_name': p.stage.name if p.stage_id else 'Order',
                      'payment_mode': p.payment_mode, **({} if staff else {'include_in_cost': p.include_in_cost}),
                      'kind': p.expense_type or 'other', 'amount': money(p.amount), 'date': p.date,
                      'from_name': p.from_account.name if p.from_account_id else '', 'to_name': p.to_account.name, 'notes': p.notes,
                      'actor': p.created_by, 'void': p.void, 'void_reason': p.void_reason}
                     for p in expense_rows],
        'expense_total': money(sum((p.amount for p in payments if not p.void), ZERO)),
        'credit_total': money(sum((p.amount for p in payments if not p.void and p.payment_mode == 'credit'), ZERO)),
        'cash_total': money(sum((p.amount for p in payments if not p.void and p.payment_mode == 'cash'), ZERO)),
        'pricing': None,
    }
    if staff:
        return {'production': production}
    receipts = list(order.transactions.filter(kind='receipt', void=False, affect_from=True)
                    .select_related('to_account').order_by('date', 'id'))
    received = sum((t.amount for t in receipts), ZERO)
    remaining = bill.total - bill.write_off - received if bill else ZERO
    fully_paid = bool(bill and received == bill.total)
    paid_on = receipts[-1].date if fully_paid and receipts else None
    production.update({
        'pricing': bill.snapshot if bill else pricing(order),
        'costing_extras': order.costing_extras,
        'costing_commissions': order.costing_commissions,
        'bill': ({'id': bill.pk, 'number': bill.number, 'date': bill.date, 'due_on': bill.due_on,
                  'closed': bill.closed, 'quantity': bill.quantity, 'actor': bill.created_by, 'paid_on': paid_on,
                  'fully_paid': fully_paid,
                  'status': 'Closed' if fully_paid else 'Written off' if remaining <= 0 else 'Payment due',
                  'receipts': [{'id': t.pk, 'number': t.number, 'date': t.date, 'account': t.to_account.name,
                                'amount': money(t.amount), 'actor': t.created_by} for t in receipts],
                  'costed': money(bill.expense_total),
                  'commission': bill.snapshot.get('commission_total', '0.00'),
                  'write_off': money(bill.write_off), 'total': money(bill.total), 'received': money(received), 'pending': money(max(remaining, ZERO)),
                  'age_days': max(0, (timezone.localdate() - bill.date).days) if remaining > 0 else 0,
                  'overdue_days': max(0, (timezone.localdate() - bill.due_on).days) if bill.due_on and remaining > 0 else 0,
                  'rate': bill.snapshot.get('rate'), 'lines': bill.snapshot.get('lines', [])} if bill else None),
        'bill_history': [{'id': b.pk, 'number': b.number, 'date': b.date, 'void_reason': b.void_reason,
                                          'actor': b.updated_by} for b in order.bills.all() if b.void],
    })
    return {'production': production}


def reorder(order, item, position):
    stages = list(order.stages.exclude(pk=item.pk).order_by('position', 'pk'))
    index = integer(position, 1, len(stages) + 1) - 1
    stages.insert(index, item)
    for index, stage in enumerate(stages, 1):
        stage.position = index
    OrderStage.objects.bulk_update(stages, ['position'])
    quantity_state(order, stages=stages)


def set_stage(order, item, state, actor):
    if state not in ('pending', 'active', 'done'):
        raise ValidationError('Choose a valid stage progress.')
    if state == 'done' and item.code == 'billing' and order.pricing_mode == 'production' and not active_bill(order):
        raise ValidationError('Apply the customer bill before completing Billing.')
    if state == 'active':
        if employee_for(actor) and order.stages.filter(code__in=OWNER_STAGES, state='active').exists():
            raise PermissionDenied('An owner must release the current stage before work can move.')
        OrderStage.objects.filter(order=order, state='active').exclude(pk=item.pk).update(
            state='pending', updated_by=actor.username, updated_at=timezone.now())
        order.status = item.code if item.code in SPECIAL else 'confirmed'
    elif item.state == 'active' or order.status == 'ready' and state != 'done':
        order.status = 'confirmed'
    order.current_stage = None
    item.state = state
    stamp(item, actor)
    if not order.stages.exclude(state='done').exists():
        order.current_stage = None
        order.status = 'ready'
    order.save(update_fields=['current_stage', 'status'])


def mutate(action, data, actor):
    from .services import record, validate
    from .forms import TransactionForm
    if action.startswith('fabric_color.'):
        from .fabric_colors import mutate as color_mutate
        return color_mutate(action, data, actor)
    if action.startswith('production_stage.'):
        item = record(OrderStage, data.get('id'))
        order = checked_stage(item, actor)
        if action == 'production_stage.move':
            checked_order(order, actor, owner_only=True)
            reorder(order, item, data.get('position'))
            message = f'Stage moved · {item.name} · Position {item.position}'
        elif action == 'production_stage.transfer':
            target = record(OrderStage, data.get('target'))
            if target.order_id != order.pk or target.pk == item.pk:
                raise ValidationError('Select another stage from this order.')
            checked_stage(target, actor)
            if data.get('complete') in (True, 'true', 'on', '1'):
                set_stage(order, item, 'done', actor)
            set_stage(order, target, 'active', actor)
            message = f'Work transferred · {item.name} → {target.name}'
        elif action == 'production_stage.save':
            if 'name' in data and data['name'] != item.name:
                checked_order(order, actor, owner_only=True)
                name = text(data['name'], 'Stage name', 80, True)
                if order.stages.filter(name__iexact=name).exclude(pk=item.pk).exists():
                    raise ValidationError('Use a different stage name within this order.')
                item.name = name
            item.notes = text(data.get('notes', item.notes), 'Notes', 3000)
            set_stage(order, item, data.get('state', item.state), actor)
            message = f'Stage updated · {item.name} · {item.get_state_display()}'
        else:
            raise ValidationError('Unknown stage action.')
    elif action == 'cutting.clear':
        order = checked_order(record(Order, data.get('order')), actor, owner_only=True, writable=False)
        order.require_active()
        editable_pricing(order)
        if str(data.get('confirm_number', '')).strip() != order.number:
            raise ValidationError('Type the exact order ID to confirm.')
        books = order.cutting_books.all()
        count = books.count()
        if not count:
            raise ValidationError('The cutting book is already empty.')
        # Removing production data never reverses a money movement.
        Transaction.objects.filter(cutting_book__in=books).update(cutting_book=None)
        QuantityChange.objects.filter(book__in=books).delete()
        books.delete()
        order.selling_price_override = None
        order.save(update_fields=['selling_price_override'])
        message = f'Cutting book deleted · {order.number} · {count} products'
    elif action.startswith('cutting.'):
        book = record(CuttingBook, data['id']) if data.get('id') else CuttingBook(order=record(Order, data.get('order')))
        order = checked_order(book.order, actor)
        if order.pricing_mode == 'legacy' and order.total:
            raise ValidationError('This older priced order retains its existing ledger. Finish its existing billing before changing production pricing.')
        if action == 'cutting.delete':
            if not book.pk:
                raise ValidationError('Choose a product to remove.')
            if book.expenses.filter(void=False).exists() or book.quantity_changes.filter(void=False).exists():
                raise ValidationError('Reverse the linked expenses and quantity changes first.')
            book.expenses.update(cutting_book=None)
            book.quantity_changes.all().delete()
            name = book.name
            book.delete()
            message = f'Cutting book removed · {name}'
        elif action == 'cutting.save':
            name = text(data.get('name'), 'Product name', 120, True)
            if order.cutting_books.filter(name__iexact=name).exclude(pk=book.pk).exists():
                raise ValidationError('Use a different product name within this order.')
            if not book.pk and order.cutting_books.count() >= 50:
                raise ValidationError('An order supports up to 50 products.')
            sizes, rows = data.get('sizes'), data.get('rows')
            if not isinstance(sizes, list) or not 1 <= len(sizes) <= 30:
                raise ValidationError('Add between 1 and 30 sizes.')
            sizes = [text(s, 'Size', 16, True) for s in sizes]
            if len({s.casefold() for s in sizes}) != len(sizes):
                raise ValidationError('Size names must be unique.')
            if not isinstance(rows, list) or not 1 <= len(rows) <= 200:
                raise ValidationError('Add between 1 and 200 fabric rows.')
            cleaned = []
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get('quantities'), dict):
                    raise ValidationError('Enter a valid size/quantity table.')
                cleaned.append({'color': text(row.get('color'), 'Fabric / colour', 120, True),
                                'weight': str(decimal(row.get('weight'), 3, '999999999.999')),
                                'notes': text(row.get('notes'), 'Fabric note', 300),
                                'quantities': {size: integer(row['quantities'].get(size, 0)) for size in sizes}})
            book.name, book.sizes, book.rows = name, sizes, cleaned
            if expected(book) > 1000000:
                raise ValidationError('A product supports up to 1,000,000 expected pieces.')
            override = data.get('weight_override')
            book.weight_override = decimal(override, 3, '999999999.999') if override not in (None, '') else None
            book.weight_reason = text(data.get('weight_reason'), 'Weight reason', 300, book.weight_override is not None)
            book.notes = text(data.get('notes'), 'Book notes', 3000)
            stamp(book, actor)
            if 'colors' in data:
                from .fabric_colors import selected
                book.colors.set(selected(data['colors'], book))
            quantity_state(order)
            message = f'Cutting book saved · {book.name} · {expected(book)} pieces'
        else:
            raise ValidationError('Unknown cutting-book action.')
    elif action.startswith('quantity.'):
        item = record(QuantityChange, data['id']) if data.get('id') else QuantityChange(
            stage=record(OrderStage, data.get('stage')), book=record(CuttingBook, data.get('book')))
        order = checked_stage(item.stage, actor)
        if action == 'quantity.add' and item.stage.code in OWNER_STAGES:
            raise ValidationError('Adjust pieces on a production stage instead.')
        if item.book.order_id != order.pk:
            raise ValidationError('Choose a product from this order.')
        if action == 'quantity.add' and not item.pk:
            item.delta = integer(data.get('delta'), -1000000, 1000000)
            if not item.delta:
                raise ValidationError('Enter pieces added or removed, other than zero.')
            item.reason = text(data.get('reason'), 'Reason', 500, True)
            stamp(item, actor)
            message = f'Quantity changed · {item.book.name} · {item.delta:+d} pieces · {item.reason}'
        elif action == 'quantity.void' and item.pk:
            if item.void:
                raise ValidationError('This quantity change is already reversed.')
            item.void, item.void_reason = True, text(data.get('reason'), 'Reason', 300, True)
            stamp(item, actor)
            message = f'Quantity change reversed · {item.book.name} · {item.void_reason}'
        else:
            raise ValidationError('Unknown quantity action.')
        quantity_state(order)
    elif action == 'stage_expense.save':
        stage = record(OrderStage, data.get('stage'))
        order = checked_stage(stage, actor)
        if stage.code in OWNER_STAGES:
            raise ValidationError('Add expenses on a production stage instead.')
        if data.get('kind') not in ('travel', 'other'):
            raise ValidationError('Choose Travel or Other expense.')
        product = record(CuttingBook, data['product']) if data.get('product') else None
        if product and product.order_id != order.pk:
            raise ValidationError('Choose a product from this order.')
        note = text(data.get('notes'), 'Expense description', 1000, True)
        form = validate(TransactionForm({'kind': 'payment', 'payment_mode': data.get('payment_mode', 'cash'), 'date': data.get('date'), 'from_account': data.get('from_account'),
            'to_account': data.get('to_account'), 'amount': data.get('amount'), 'category': ('Travel' if data['kind'] == 'travel' else 'Production') + ' · ' + stage.name[:60],
            'notes': note, 'reference': data.get('reference', ''), 'order': order.pk}))
        item = form.save(commit=False)
        if item.date > timezone.localdate():
            raise ValidationError('Record actual payments today or on an earlier date.')
        item.stage, item.cutting_book, item.expense_type = stage, product, data['kind']
        from .daybook import posting, clock
        item.time = clock(data.get('time'))
        if item.kind == 'credit':
            item.affect_from, item.affect_to = False, True
        posting(item)
        stamp(item, actor)
        RecordChange.objects.create(kind='transaction', record_id=item.pk, actor=actor.username, action='save', description=f'Stage expense · {order.number}')
        message = f'{"Credit recorded" if item.kind == "credit" else "Expense paid"} · {order.number} · {stage.name} · ₹{money(item.amount)}'
    elif action == 'stage_expense.void':
        item = record(Transaction, data.get('id'))
        if not item.stage_id:
            raise ValidationError('Choose a stage payment.')
        # Owners can correct an actual payment without rewriting an issued bill.
        order = checked_order(item.order, actor, owner_only=True, writable=False)
        order.require_active()
        from .daybook import assert_visible
        assert_visible(item)
        if item.void:
            raise ValidationError('This payment has already been reversed.')
        item.void, item.void_reason = True, text(data.get('reason'), 'Reason', 240, True)
        stamp(item, actor)
        RecordChange.objects.create(kind='transaction', record_id=item.pk, actor=actor.username, action='void', description=item.void_reason)
        message = f'Stage expense reversed · {item.number} · {item.void_reason}'
    elif action == 'costing.expenses':
        order = checked_order(record(Order, data.get('order')), actor, owner_only=True)
        ids = data.get('selected')
        rows = order.transactions.filter(kind__in=['payment', 'credit'], void=False)
        allowed = set(rows.values_list('pk', flat=True))
        if not isinstance(ids, list) or any(type(i) is not int for i in ids) or not set(ids) <= allowed:
            raise ValidationError('Select expenses from this order only.')
        for item in rows:
            included = item.pk in ids
            if item.include_in_cost != included:
                item.include_in_cost = included
                stamp(item, actor)
                RecordChange.objects.create(kind='transaction', record_id=item.pk, actor=actor.username,
                    action='costing', description='Included in costing' if included else 'Excluded from costing')
        message = f'Costing expenses saved · {order.number} · {len(set(ids))} selected'
    elif action == 'costing.price':
        order = checked_order(record(Order, data.get('order')), actor, owner_only=True)
        if 'rate' not in data:
            raise ValidationError('Enter a price per piece or choose the calculated price.')
        if data['rate'] is None:
            order.selling_price_override = None
            message = f'Calculated selling price restored · {order.number}'
        else:
            rate = decimal(data['rate'])
            if rate <= ZERO:
                raise ValidationError('Enter a selling price greater than zero.')
            if rate * quantity_state(order)['final'] > Decimal('999999999999.99'):
                raise ValidationError('The bill total must be below ₹1 trillion.')
            order.selling_price_override = rate
            message = f'Selling price set · {order.number} · ₹{money(rate)} per piece'
        stamp(order, actor)
    elif action == 'costing.save':
        book = record(CuttingBook, data.get('id')) if not data.get('order') else None
        order = checked_order(record(Order, data['order']) if book is None else book.order, actor, owner_only=True)
        extras, commissions = data.get('extras', []), data.get('commissions', [])
        if not isinstance(extras, list) or not isinstance(commissions, list) or len(extras) > 30 or len(commissions) > 30:
            raise ValidationError('Use up to 30 additions or commission entries per product.')
        clean = []
        for item in extras:
            if not isinstance(item, dict) or item.get('mode') not in ('fixed', 'per_piece', 'percent'):
                raise ValidationError('Choose Fixed, Per piece or % of cost for each addition.')
            if book is None and item['mode'] != 'per_piece':
                raise ValidationError('Order-wide profit and additions use a rate per piece.')
            clean.append({'label': text(item.get('label'), 'Addition name', 100, True),
                          'mode': item['mode'], 'amount': money(decimal(item.get('amount')))})
        recipients, clean_commissions = set(), []
        for item in commissions:
            if not isinstance(item, dict):
                raise ValidationError('Enter a valid staff commission.')
            staff = record(Staff, item.get('staff'))
            if staff.archived or staff.account.archived or staff.pk in recipients:
                raise ValidationError('Choose a different active staff member for each commission.')
            recipients.add(staff.pk)
            clean_commissions.append({'staff': staff.pk, 'rate': money(decimal(item.get('rate'), maximum='9999999999.99'))})
        if book is None:
            order.costing_extras, order.costing_commissions = clean, clean_commissions
            stamp(order, actor)
        else:
            if order.costing_extras is not None or order.costing_commissions is not None:
                raise ValidationError('Manage profit and commission for the whole order.')
            book.extras, book.commissions = clean, clean_commissions
            stamp(book, actor)
        message = f'Costing saved · {order.number}'
    elif action == 'bill.apply':
        order = checked_order(record(Order, data.get('order')), actor, owner_only=True)
        if order.pricing_mode == 'legacy' and order.total:
            raise ValidationError('This older order already has a posted value; another bill would duplicate it.')
        result = pricing(order)
        if result['errors']:
            raise ValidationError(result['errors'])
        try:
            bill_date = date.fromisoformat(str(data.get('date')))
            due = date.fromisoformat(str(data['due_on'])) if data.get('due_on') else None
        except (ValueError, TypeError):
            raise ValidationError('Enter valid bill and payment-due dates.')
        if not order.placed_on <= bill_date <= timezone.localdate() or due and due < bill_date:
            raise ValidationError('Bill today or after the order date; payment due cannot be earlier than the bill.')
        bill = OrderBill(order=order, date=bill_date, due_on=due, quantity=result['quantity'],
            expense_total=Decimal(result['expense_total']), total=Decimal(result['total']), snapshot={**result, 'order_number': order.number,
                'order_name': order.title, 'customer': order.customer.name, 'phone': order.customer.phone,
                'address': ', '.join(filter(None, [order.customer.address, order.customer.locality, order.customer.district, order.customer.state, order.customer.pin_code]))})
        stamp(bill, actor)
        for line in result['lines']:
            for row in line['commissions']:
                if Decimal(row['amount']):
                    BillCommission.objects.create(bill=bill, staff_id=row['staff'], product_name=line['name'],
                        quantity=line['final'], rate=row['rate'], amount=row['amount'])
        order.pricing_mode = 'production'
        order.save(update_fields=['pricing_mode'])
        stage = order.stages.filter(code='billing').first()
        if stage:
            set_stage(order, stage, 'done', actor)
        message = f'Bill applied · {bill.number} · {order.number} · ₹{money(bill.total)}'
    elif action == 'bill.void':
        bill = record(OrderBill, data.get('id'))
        if not bill.order_id:
            raise ValidationError('A deleted order’s bill is read-only.')
        order = checked_order(bill.order, actor, owner_only=True, writable=False)
        order.require_active()
        if bill.closed or bill.write_off:
            raise ValidationError('Reopen the bill before reversing it.')
        if bill.void:
            raise ValidationError('This bill is already reversed.')
        if order.transactions.filter(kind='receipt', void=False).exists():
            raise ValidationError('Reverse linked customer receipts before reversing this bill.')
        bill.void, bill.void_reason = True, text(data.get('reason'), 'Reason', 300, True)
        stamp(bill, actor)
        stage = order.stages.filter(code='billing').first()
        if stage:
            set_stage(order, stage, 'pending', actor)
        message = f'Bill reversed · {bill.number} · {bill.void_reason}'
    else:
        raise ValidationError('Unknown production action.')
    return log(order, actor, action, message)
