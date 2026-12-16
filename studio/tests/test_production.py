import io
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from pypdf import PdfReader
from studio.models import (Account, Staff, Workspace, Order, CuttingBook, OrderBill,
                          BillCommission, Transaction, OrderStage, QuantityChange)


class ProductionTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_superuser('owner', password='Production-password-839!')
        self.worker = User.objects.create_user('worker')
        self.outsider = User.objects.create_user('outsider')
        self.staff = Staff.objects.create(account=Account.objects.create(name='Tailor', kind='staff'), user=self.worker, role='Tailor')
        Staff.objects.create(account=Account.objects.create(name='Other tailor', kind='staff'), user=self.outsider, role='Tailor')
        self.bank = Account.objects.create(name='Bank', kind='company', opening_balance='10000')
        self.supplier = Account.objects.create(name='Fabric shop', kind='supplier')
        self.customer = Account.objects.create(name='Buyer', kind='customer')
        Workspace.objects.create(pk=1)
        self.today = timezone.localdate()
        self.created = self.today - timedelta(days=10)
        self.client.force_login(self.owner)
        self.ok('order.save', {'title': 'Shirts', 'customer': self.customer.pk, 'assigned_staff': [self.staff.pk],
                              'placed_on': self.created.isoformat(), 'due_on': (self.today + timedelta(days=5)).isoformat()})
        self.order = Order.objects.get()
        self.ok('order_stage.add', {'order':self.order.pk,'name':'Stitching','position':2})
        self.ok('order_stage.add', {'order':self.order.pk,'name':'Printing','position':3})
        self.cut = self.order.stages.get(code='cutting')
        self.stitch = self.order.stages.get(name='Stitching')
        self.bill_stage = self.order.stages.get(code='billing')

    def post(self, action, data, staff=False, **kwargs):
        return self.client.post('/api/staff/action/' if staff else '/api/action/', {
            'action': action, 'data': data, 'revision': Workspace.objects.get(pk=1).revision,
            'request_id': str(uuid4()), **kwargs}, content_type='application/json')

    def ok(self, action, data, **kwargs):
        response = self.post(action, data, **kwargs)
        self.assertEqual(response.status_code, 200, response.content)
        return response

    def book(self, count=100, name='Shirts'):
        self.ok('cutting.save', {'order': self.order.pk, 'name': name, 'sizes': ['M'],
            'rows': [{'color': 'Navy', 'weight': '12.500', 'quantities': {'M': count}}]})
        return CuttingBook.objects.latest('pk')

    def expense(self, amount='4000', product=None, **kwargs):
        return self.ok('stage_expense.save', {'stage': self.cut.pk, 'date': self.today.isoformat(), 'kind': 'other',
            'from_account': self.bank.pk, 'to_account': self.supplier.pk, 'amount': amount, 'notes': 'Fabric purchase',
            'product': product}, **kwargs)

    def apply(self, **extra):
        return self.ok('bill.apply', {'order': self.order.pk, 'date': self.today.isoformat(), **extra})

    def state(self):
        return self.client.get('/api/state/').json()

    def balance(self, account):
        return next(a['balance'] for a in self.state()['accounts'] if a['id'] == account.pk)

    def test_cutting_matrix_and_manual_weight_have_exact_totals_and_exports(self):
        sizes = ['S', 'M', 'L']
        rows = [{'color': c, 'weight': w, 'quantities': dict.fromkeys(sizes, n)} for c, w, n in
                [('Brown', '46.300', 34), ('Navy', '41.400', 36), ('Blue', '40.000', 27), ('Orange', '37.300', 34)]]
        data = {'order': self.order.pk, 'name': 'Korean collar', 'sizes': sizes, 'rows': rows}
        self.ok('cutting.save', data)
        prod = self.state()['orders'][0]['production']
        self.assertEqual(prod['expected'], 393)
        self.assertEqual(prod['books'][0]['total_weight'], '165.000')
        self.assertEqual(self.balance(self.customer), '0.00')
        book = CuttingBook.objects.get()
        self.assertEqual(self.post('cutting.save', {**data, 'id': book.pk, 'weight_override': '168'}).status_code, 400)
        self.ok('cutting.save', {**data, 'id': book.pk, 'weight_override': '168', 'weight_reason': 'Corrected scale reading'})
        pdf = self.client.get(f'/export/orders/{self.order.pk}/cutting/')
        self.assertEqual(pdf.status_code, 200)
        text = ''.join(p.extract_text() for p in PdfReader(io.BytesIO(pdf.content)).pages)
        self.assertIn('393', text); self.assertIn('168.000', text); self.assertIn('Korean collar', ' '.join(text.split()))
        csv = self.client.get(f'/export/orders/{self.order.pk}/cutting/?format=csv').content.decode()
        self.assertIn('168.000,131,131,131,393', csv)

    def test_quantity_history_tracks_each_stage_and_prevents_negative_intermediate_counts(self):
        book = self.book(100)
        self.ok('quantity.add', {'stage': self.stitch.pk, 'book': book.pk, 'delta': -7, 'reason': 'Damaged seams'})
        printing = self.order.stages.get(name='Printing')
        self.ok('quantity.add', {'stage': printing.pk, 'book': book.pk, 'delta': 2, 'reason': 'Recovered pieces'})
        p = self.state()['orders'][0]['production']
        self.assertEqual((p['expected'], p['final']), (100, 95))
        self.assertEqual(p['stage_quantities'][str(self.stitch.pk)], {'before': 100, 'change': -7, 'after': 93})
        self.assertEqual(self.post('quantity.add', {'stage': self.cut.pk, 'book': book.pk, 'delta': -101, 'reason': 'Too many'}).status_code, 400)
        self.assertEqual(QuantityChange.objects.count(), 2)
        self.assertEqual(self.post('quantity.add', {'stage': self.cut.pk, 'book': book.pk, 'delta': 1, 'reason': ''}).status_code, 400)

    def test_reordering_and_transferring_preserve_contiguous_positions_and_progress(self):
        self.ok('production_stage.move', {'id': self.bill_stage.pk, 'position': 1})
        self.assertEqual(list(self.order.stages.values_list('position', flat=True)), [1, 2, 3, 4, 5])
        self.assertEqual(self.order.stages.first().pk, self.bill_stage.pk)
        self.ok('production_stage.save', {'id': self.cut.pk, 'state': 'active'})
        self.ok('production_stage.transfer', {'id': self.cut.pk, 'target': self.stitch.pk, 'complete': True})
        p = self.state()['orders'][0]['production']
        self.assertEqual(p['progress'], 20)
        self.assertEqual(self.order.stages.filter(state='active').count(), 1)
        self.order.refresh_from_db(); self.assertEqual(self.order.stages.get(state='active').pk, self.stitch.pk)
        self.book(); self.expense()
        for stage in self.order.stages.exclude(state='done').exclude(code='billing'):
            self.ok('production_stage.save', {'id': stage.pk, 'state': 'done'})
        self.apply()
        self.assertEqual(self.post('production_stage.save', {'id': self.cut.pk, 'state': 'active'}).status_code, 400)
        self.assertEqual(self.state()['orders'][0]['production']['progress'], 100)

    def test_staff_expense_posts_a_real_payment_without_exposing_balances(self):
        self.client.force_login(self.worker)
        response = self.expense('1234.56', staff=True)
        payment = Transaction.objects.get()
        self.assertEqual(payment.created_by, 'worker'); self.assertEqual(payment.stage_id, self.cut.pk)
        staff_state = response.json()['state']
        self.assertNotIn('accounts', staff_state)
        self.assertTrue(all(set(r) == {'id', 'name'} for rows in staff_state['expense_accounts'].values() for r in rows))
        self.assertIsNone(staff_state['orders'][0]['production']['pricing'])
        self.client.force_login(self.owner)
        self.assertEqual(self.balance(self.bank), '8765.44')
        self.assertEqual(self.state()['summary']['payments'], '1234.56')
        self.assertEqual(self.balance(self.customer), '0.00')

    def test_cross_order_and_owner_only_actions_are_protected(self):
        book = self.book()
        other = Order.objects.create(title='Other', customer=self.customer, due_on=self.today, pricing_mode='production')
        foreign = OrderStage.objects.create(order=other, name='Cutting', code='cutting')
        self.client.force_login(self.worker)
        self.assertEqual(self.post('production_stage.transfer', {'id': self.cut.pk, 'target': foreign.pk}, staff=True).status_code, 400)
        self.assertEqual(self.post('quantity.add', {'stage': foreign.pk, 'book': book.pk, 'delta': -1, 'reason': 'Test'}, staff=True).status_code, 403)
        self.assertEqual(self.post('costing.save', {'id': book.pk}, staff=True).status_code, 403)
        self.assertEqual(self.post('bill.apply', {'order': self.order.pk}, staff=True).status_code, 403)
        self.client.force_login(self.outsider)
        self.assertEqual(self.post('cutting.save', {'id': book.pk}, staff=True).status_code, 403)
        self.assertEqual(self.client.get(f'/export/orders/{self.order.pk}/cutting/').status_code, 403)

    def test_costing_bill_commission_receipts_and_reversal_are_exact_and_not_duplicated(self):
        book = self.book()
        self.expense()
        self.ok('costing.save', {'id': book.pk, 'extras': [{'label': 'Profit', 'mode': 'per_piece', 'amount': '20'}],
            'commissions': [{'staff': self.staff.pk, 'rate': '2'}]})
        self.assertEqual(self.balance(self.customer), '0.00')
        p = self.state()['orders'][0]['production']['pricing']
        self.assertEqual(p['total'], '6200.00'); self.assertEqual(p['lines'][0]['unit_cost'], '40.0000')
        key = str(uuid4()); rev = Workspace.objects.get(pk=1).revision
        payload = {'order': self.order.pk, 'date': self.today.isoformat()}
        self.ok('bill.apply', payload, request_id=key, revision=rev)
        self.ok('bill.apply', payload, request_id=key, revision=rev)
        self.assertEqual(OrderBill.objects.count(), 1); self.assertEqual(BillCommission.objects.count(), 1)
        self.assertEqual(self.balance(self.customer), '6200.00')
        self.assertEqual(self.balance(self.staff.account), '-200.00')
        self.assertEqual(self.balance(self.bank), '6000.00')
        self.assertEqual(self.state()['summary']['receipts'], '0.00')
        self.assertEqual(len(self.state()['journal_entries']), 2)
        bill = OrderBill.objects.get()
        self.assertEqual(self.client.get(f'/export/bills/{bill.pk}/').status_code, 200)
        self.assertEqual(self.post('quantity.add', {'stage': self.cut.pk, 'book': book.pk, 'delta': 1, 'reason': 'Late'}).status_code, 400)
        self.assertEqual(self.post('costing.save', {'id': book.pk, 'extras': []}).status_code, 400)
        self.ok('transaction.save', {'kind': 'receipt', 'date': self.today.isoformat(), 'from_account': self.customer.pk,
            'to_account': self.bank.pk, 'amount': '6200', 'category': 'Bill payment', 'order': self.order.pk})
        self.assertEqual(self.balance(self.customer), '0.00')
        self.assertEqual(self.post('bill.void', {'id': bill.pk, 'reason': 'Correction'}).status_code, 400)
        receipt = Transaction.objects.get(kind='receipt')
        self.ok('transaction.void', {'id': receipt.pk, 'reason': 'Payment correction'})
        self.ok('bill.void', {'id': bill.pk, 'reason': 'Bill correction'})
        self.assertEqual(self.balance(self.customer), '0.00')
        self.assertEqual(self.balance(self.staff.account), '0.00')
        self.assertEqual(self.balance(self.bank), '6000.00')

    def test_shared_cost_rounding_does_not_lose_a_paise(self):
        self.book(1, 'A'); self.book(1, 'B'); self.book(1, 'C')
        self.expense('100')
        lines = self.state()['orders'][0]['production']['pricing']['lines']
        self.assertEqual([p['shared_cost'] for p in lines], ['33.33', '33.33', '33.34'])
        self.assertEqual({p['rate'] for p in lines}, {'33.3333'})
        self.assertEqual(sum(Decimal(p['amount']) for p in lines), Decimal('100'))
        self.apply()
        self.assertEqual(OrderBill.objects.get().total, Decimal('100.00'))

    def test_one_selling_price_across_products_and_separate_cash_and_credit_totals(self):
        first, second = self.book(45, 'A'), self.book(50, 'B')
        self.expense('900', first.pk)
        self.ok('stage_expense.save', {'stage': self.stitch.pk, 'date': str(self.today), 'kind': 'other',
            'payment_mode': 'credit', 'to_account': self.supplier.pk, 'amount': '50',
            'notes': 'Stitching', 'product': second.pk})
        selected = list(Transaction.objects.values_list('id', flat=True))
        self.expense('20')
        self.ok('costing.expenses', {'order': self.order.pk, 'selected': selected})
        self.ok('costing.save', {'order': self.order.pk,
            'extras': [{'label': 'Profit', 'mode': 'per_piece', 'amount': '5'}],
            'commissions': [{'staff': self.staff.pk, 'rate': '2'}]})
        p = self.state()['orders'][0]['production']
        self.assertEqual((p['cash_total'], p['credit_total'], p['expense_total']), ('920.00', '50.00', '970.00'))
        price = p['pricing']
        self.assertEqual((price['expense_total'], price['rate'], price['total']), ('950.00', '17.0000', '1615.00'))
        self.assertEqual([l['direct_cost'] for l in price['lines']], ['900.00', '50.00'])
        self.assertEqual([l['amount'] for l in price['lines']], ['765.00', '850.00'])
        self.apply()
        bill = OrderBill.objects.get()
        self.assertEqual([l['rate'] for l in bill.snapshot['lines']], ['17.0000', '17.0000'])
        self.assertEqual(self.balance(self.customer), '1615.00')
        self.assertEqual(self.balance(self.staff.account), '-190.00')
        pdf = self.client.get(f'/export/bills/{bill.pk}/')
        self.assertEqual(PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text().count('17.0000'), 2)
        late = self.post('stage_expense.save', {'stage': self.cut.pk, 'date': self.today.isoformat(), 'kind': 'other',
                         'from_account': self.bank.pk, 'to_account': self.supplier.pk, 'amount': '40', 'notes': 'Late'})
        self.assertEqual(late.status_code, 400)
        self.assertEqual(self.state()['orders'][0]['production']['bill']['lines'], bill.snapshot['lines'])

    def test_wasted_product_cost_is_spread_over_remaining_pieces(self):
        first = self.book(8, 'A')
        self.book(5, 'B')
        self.expense('50', first.pk)
        self.ok('quantity.add', {'stage': self.stitch.pk, 'book': first.pk, 'delta': -8, 'reason': 'Damaged'})
        self.apply()
        lines = OrderBill.objects.get().snapshot['lines']
        self.assertEqual([(l['final'], l['rate'], l['amount']) for l in lines],
                         [(0, '10.0000', '0.00'), (5, '10.0000', '50.00')])

    def test_financial_stages_do_not_take_new_expenses_or_quantity_changes(self):
        book = self.book()
        for stage in self.order.stages.filter(code__in=['billing', 'costing']):
            with self.subTest(stage=stage.name):
                self.assertEqual(self.post('quantity.add', {'stage': stage.pk, 'book': book.pk,
                    'delta': 1, 'reason': 'Recovered'}).status_code, 400)
                for mode in ('cash', 'credit'):
                    result = self.post('stage_expense.save', {'stage': stage.pk, 'date': str(self.today),
                        'kind': 'other', 'payment_mode': mode, 'from_account': self.bank.pk,
                        'to_account': self.supplier.pk, 'amount': '20', 'notes': 'Printing'})
                    self.assertEqual(result.status_code, 400)
        self.assertFalse(QuantityChange.objects.exists())
        self.assertFalse(Transaction.objects.exists())

    def test_manual_price_is_per_piece_and_commission_is_independent(self):
        first = self.book(45, 'A')
        self.book(50, 'B')
        self.expense('950', first.pk)
        self.ok('costing.save', {'order': self.order.pk, 'extras': [{'label': 'Profit', 'amount': '5', 'mode': 'per_piece'}],
            'commissions': [{'staff': self.staff.pk, 'rate': '2'}]})
        data = {'order': self.order.pk, 'rate': '16.25'}
        self.ok('costing.price', data)
        price = self.state()['orders'][0]['production']['pricing']
        self.assertEqual((price['calculated_rate'], price['manual_rate'], price['total'], price['price_adjustment']),
                         ('17.0000', '16.25', '1543.75', '-71.25'))
        self.assertEqual([l['amount'] for l in price['lines']], ['731.25', '812.50'])
        self.assertEqual(self.balance(self.customer), '0.00')
        self.ok('quantity.add', {'book': first.pk, 'stage': self.stitch.pk, 'delta': -5, 'reason': 'Damaged'})
        self.expense('40')
        self.apply()
        bill = OrderBill.objects.get()
        self.assertEqual(bill.snapshot['calculated_total'], '1620.00')
        self.assertEqual(bill.snapshot['manual_rate'], '16.25')
        self.assertEqual([l['rate'] for l in bill.snapshot['lines']], ['16.2500', '16.2500'])
        self.assertEqual(self.balance(self.customer), '1462.50')
        self.assertEqual(self.balance(self.staff.account), '-180.00')
        for rate in (None, '20'):
            self.assertEqual(self.post('costing.price', {**data, 'rate': rate}).status_code, 400)
        self.ok('bill.void', {'id': bill.pk, 'reason': 'Correct price'})
        self.ok('costing.price', {**data, 'rate': None})
        price = self.state()['orders'][0]['production']['pricing']
        self.assertIsNone(price['manual_rate'])
        self.assertEqual((price['total'], price['rate']), ('1620.00', '18.0000'))
        bill.refresh_from_db()
        self.assertEqual(bill.total, Decimal('1462.50'))

    def test_manual_price_validation_and_access(self):
        self.book(2)
        data = {'order': self.order.pk}
        for rate in ('', '0', '1.005', '-25', 'NaN', '500000000000'):
            self.assertEqual(self.post('costing.price', {**data, 'rate': rate}).status_code, 400)
        self.ok('costing.price', {**data, 'rate': '32.50'})
        self.assertEqual(self.post('costing.price', data).status_code, 400)
        self.client.force_login(self.worker)
        self.assertEqual(self.post('costing.price', {**data, 'rate': None}, staff=True).status_code, 403)
        worker_order = self.client.get('/api/staff/state/').json()['orders'][0]
        self.assertNotIn('selling_price_override', worker_order)
        self.assertIsNone(worker_order['production']['pricing'])
        self.client.force_login(self.owner)
        self.apply()
        self.assertEqual(self.balance(self.customer), '65.00')

    def test_staff_cannot_read_or_change_owner_stages_even_after_renaming(self):
        book = self.book()
        cost = self.order.stages.get(code='costing')
        self.ok('production_stage.save', {'id': cost.pk, 'name': 'Private review', 'state': 'active', 'notes': 'Owner notes'})
        self.ok('production_stage.move', {'id': cost.pk, 'position': 2})
        # Orders may still contain entries saved before financial stages were restricted.
        change = QuantityChange.objects.create(stage=cost, book=book, delta=-2, reason='Private correction')
        Transaction.objects.create(stage=cost, order=self.order, kind='credit', payment_mode='credit',
            affect_from=False, to_account=self.staff.account, amount=50, notes='Private expense')
        self.client.force_login(self.worker)
        state = self.client.get('/api/staff/state/').json()
        visible = state['orders'][0]
        self.assertEqual(visible['status'], 'confirmed')
        self.assertEqual(visible['stage_name'], 'In production')
        from studio.calendar_export import calendar_context
        month = self.order.due_on.strftime('%Y-%m')
        self.assertEqual(calendar_context(month, self.worker)['entries'][0]['status'], 'In production')
        self.assertEqual(calendar_context(month, self.owner)['entries'][0]['status'], 'Costing')
        self.assertEqual([(s['position'], s['name']) for s in visible['stages']],
                         [(1, 'Cutting'), (2, 'Stitching'), (3, 'Printing')])
        for private in ('Private review', 'Owner notes', 'Private correction', 'Private expense', 'costing', 'billing'):
            self.assertNotIn(private, str(state))
        p = visible['production']
        self.assertEqual((p['stage_count'], p['final'], p['credit_total']), (3, 98, '50.00'))
        self.assertNotIn(str(cost.pk), p['stage_quantities'])
        self.assertEqual(p['expenses'], [])
        for action, data in [
            ('production_stage.save', {'id': cost.pk, 'state': 'done'}),
            ('production_stage.transfer', {'id': self.stitch.pk, 'target': self.bill_stage.pk, 'complete': True}),
            ('production_stage.transfer', {'id': cost.pk, 'target': self.cut.pk}),
            ('production_stage.save', {'id': self.cut.pk, 'state': 'active'}),
            ('stage_expense.save', {'stage': self.bill_stage.pk}),
            ('quantity.add', {'stage': cost.pk, 'book': book.pk, 'delta': 1, 'reason': 'Extra'}),
            ('quantity.void', {'id': change.pk, 'reason': 'Change'}),
        ]:
            with self.subTest(action=action, data=data):
                self.assertEqual(self.post(action, data, staff=True).status_code, 403)
        self.assertEqual(self.order.stages.get(state='active'), cost)
        self.client.force_login(self.owner)
        self.apply()
        bill = OrderBill.objects.get()
        self.client.force_login(self.worker)
        p = self.client.get('/api/staff/state/').json()['orders'][0]['production']
        self.assertTrue(p['quantities_locked'])
        self.assertNotIn('bill', p)
        self.assertNotIn('bill_history', p)
        self.assertEqual(self.client.get(f'/export/bills/{bill.pk}/').status_code, 403)

    def test_tiny_shared_expense_never_makes_a_product_cost_negative(self):
        for name in ['A', 'B', 'C', 'D']:
            self.book(1, name)
        self.expense('0.02')
        lines = self.state()['orders'][0]['production']['pricing']['lines']
        self.assertTrue(all(Decimal(p['cost']) >= 0 for p in lines))
        self.assertEqual(sum(Decimal(p['cost']) for p in lines), Decimal('.02'))

    def test_bill_age_stops_at_payment_and_draft_costing_never_posts(self):
        self.book(10); self.expense('100')
        self.assertEqual(self.balance(self.customer), '0.00')
        self.apply(date=(self.today - timedelta(days=4)).isoformat(), due_on=(self.today - timedelta(days=2)).isoformat())
        bill = self.state()['orders'][0]['production']['bill']
        self.assertEqual((bill['age_days'], bill['overdue_days']), (4, 2))
        self.ok('transaction.save', {'kind': 'receipt', 'date': self.today.isoformat(), 'from_account': self.customer.pk,
            'to_account': self.bank.pk, 'amount': '100', 'category': 'Payment', 'order': self.order.pk})
        bill = self.state()['orders'][0]['production']['bill']
        self.assertEqual(bill['age_days'], 0); self.assertEqual(bill['pending'], '0.00')

    def test_customer_pieces_and_report_follow_invoice_dates_and_receipts(self):
        previous = self.today.replace(day=1) - timedelta(days=1)
        older = Order.objects.create(title='Earlier', customer=self.customer, pricing_mode='production',
                                     placed_on=previous, due_on=previous)
        OrderBill.objects.create(order=older, date=previous, quantity=12, expense_total=100, total=250)
        OrderBill.objects.create(order=older, date=previous, quantity=99, expense_total=100, total=300, void=True)
        def customer_stats():
            return next(a['sales'] for a in self.state()['accounts'] if a['id'] == self.customer.pk)
        book = self.book(10)
        self.ok('quantity.add', {'stage': self.cut.pk, 'book': book.pk, 'delta': -1, 'reason': 'Damaged'})
        self.assertEqual(customer_stats(), {'pieces': 12, 'monthly': 0, 'orders': 1, 'in_work': 9})
        self.expense('450')
        self.apply()
        self.assertEqual(customer_stats(), {'pieces': 21, 'monthly': 9, 'orders': 2})
        self.ok('transaction.save', {'kind': 'receipt', 'date': self.today.isoformat(), 'from_account': self.customer.pk,
            'to_account': self.bank.pk, 'amount': '123', 'category': 'Deposit', 'order': self.order.pk})
        response = self.client.get(f'/export/orders/{self.order.pk}/report/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        text = ' '.join(p.extract_text() for p in PdfReader(io.BytesIO(response.content)).pages)
        for part in ('ORDER REPORT', 'Payment due', '450.00', '123.00', '327.00', self.bank.name):
            self.assertIn(part, text)
        self.assertEqual(self.post('transaction.save', {'kind': 'payment', 'date': str(self.today),
            'from_account': self.bank.pk, 'to_account': self.supplier.pk, 'amount': '1',
            'category': 'Late payment', 'order': self.order.pk}).status_code, 400)
        self.assertEqual(self.post('order_stage.add', {'name': 'Late', 'order': self.order.pk}).status_code, 400)
        self.assertEqual(self.post('order.save', {'id': self.order.pk, 'title': 'Late', 'customer': self.customer.pk,
            'placed_on': str(self.created), 'due_on': str(self.today)}).status_code, 400)

    def test_individual_staff_exports_include_only_their_own_assignments_and_payments(self):
        Order.objects.create(title='Unassigned work', customer=self.customer, due_on=self.today)
        Transaction.objects.create(kind='payment', from_account=self.bank, to_account=self.staff.account,
                                   amount='113.25', date=self.today)
        params = {'id': self.staff.pk, 'month': str(self.today)[:7]}
        for user in (self.owner, self.worker):
            self.client.force_login(user)
            response = self.client.get('/export/staff/', params)
            text = ' '.join(p.extract_text() for p in PdfReader(io.BytesIO(response.content)).pages)
            self.assertIn('STAFF PROFILE', text)
            self.assertIn('Shirts', text)
            self.assertIn('113.25', text)
            self.assertNotIn('Unassigned work', text)
            response = self.client.get('/export/staff/', {**params, 'format': 'csv'})
            self.assertIn(self.order.number, response.content.decode())
            self.assertIn('113.25', response.content.decode())

    def test_payment_and_quantity_reversals_keep_history(self):
        book = self.book()
        self.expense('12.50')
        payment = Transaction.objects.get()
        self.ok('stage_expense.void', {'id': payment.pk, 'reason': 'Duplicate payment'})
        self.assertEqual(self.balance(self.bank), '10000.00')
        self.assertEqual(self.state()['orders'][0]['production']['expense_total'], '0.00')
        self.ok('quantity.add', {'book': book.pk, 'stage': self.stitch.pk, 'delta': -2, 'reason': 'Damaged'})
        self.ok('quantity.void', {'id': QuantityChange.objects.get().pk, 'reason': 'Recovered'})
        p = self.state()['orders'][0]['production']
        self.assertEqual(p['final'], 100); self.assertTrue(p['changes'][0]['void'])

    def test_zero_final_quantity_and_invalid_matrix_cannot_be_billed(self):
        book = self.book(0); self.expense('50')
        self.assertEqual(self.post('bill.apply', {'order': self.order.pk, 'date': self.today.isoformat()}).status_code, 400)
        bad = {'id': book.pk, 'name': 'Shirts', 'sizes': ['M', 'm'], 'rows': [{'color': 'Blue', 'weight': 'NaN', 'quantities': {'M': 1}}]}
        self.assertEqual(self.post('cutting.save', bad).status_code, 400)
        self.assertFalse(OrderBill.objects.exists())
