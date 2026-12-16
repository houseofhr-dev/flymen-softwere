import tempfile
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone

from studio.daybook import balances
from studio.models import (Account, Staff, Order, OrderFile, Workspace, Transaction,
                           CuttingBook, OrderBill, BillCommission, RecordChange, OrderReference, QuantityChange)
from studio.orders import seed_stages


class OrderDeletionTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        settings = override_settings(MEDIA_ROOT=folder.name)
        settings.enable()
        self.addCleanup(settings.disable)
        User = get_user_model()
        self.owner = User.objects.create_user('owner')
        self.worker = User.objects.create_user('worker')
        self.staff = Staff.objects.create(account=Account.objects.create(name='Worker', kind='staff'), user=self.worker, role='Follow-up')
        self.bank = Account.objects.create(name='Bank', kind='company', opening_balance=1000)
        self.customer = Account.objects.create(name='Customer', kind='customer')
        self.today = timezone.localdate()
        self.order = Order.objects.create(title='Safe deletion', customer=self.customer, due_on=self.today, pricing_mode='production')
        self.order.assigned_staff.add(self.staff)
        seed_stages(self.order, self.owner)
        self.stage = self.order.stages.get(code='cutting')
        Workspace.objects.get_or_create(pk=1)
        self.client.force_login(self.owner)

    def post(self, action, data=None, staff=False, key=None, revision=None):
        return self.client.post('/api/staff/action/' if staff else '/api/action/', {
            'action': action, 'data': data or {}, 'request_id': str(key or uuid4()),
            'revision': Workspace.objects.get(pk=1).revision if revision is None else revision,
        }, content_type='application/json')

    def ok(self, action, data=None, **kwargs):
        response = self.post(action, data, **kwargs)
        self.assertEqual(response.status_code, 200, response.content[:1500])
        return response.json()['state']

    def confirmation(self):
        return {'id': self.order.pk, 'confirm_number': self.order.number, 'reason': 'Duplicate order entered'}

    def upload(self):
        response = self.client.post(f'/api/orders/{self.order.pk}/files/', {
            'file': SimpleUploadedFile('instructions.txt', b'Preserve my order file'), 'kind': 'media',
            'revision': Workspace.objects.get(pk=1).revision, 'request_id': str(uuid4()),
        })
        self.assertEqual(response.status_code, 200, response.content[:500])
        return OrderFile.objects.get(order=self.order)

    def test_confirmation_reason_revision_and_owner_permissions_are_required(self):
        for data in ({'id': self.order.pk}, {**self.confirmation(), 'confirm_number': 'Wrong'},
                     {**self.confirmation(), 'reason': ''}, {**self.confirmation(), 'reason': 'no'}):
            self.assertEqual(self.post('order.trash', data).status_code, 400)
        self.assertEqual(self.post('order.archive', {'id': self.order.pk}).status_code, 400)
        self.assertEqual(self.post('order.delete', self.confirmation()).status_code, 400)
        self.assertEqual(self.post('order.trash', self.confirmation(), revision=-1).status_code, 409)
        self.client.force_login(self.worker)
        for action in ('order.trash', 'order.delete', 'order.restore'):
            self.assertEqual(self.post(action, self.confirmation(), staff=True).status_code, 403)
            self.assertEqual(self.post(action, self.confirmation()).status_code, 403)
        self.order.refresh_from_db()
        self.assertFalse(self.order.archived)

    def test_recycle_and_restore_preserve_ledger_bill_commission_stages_and_files(self):
        from studio.calendar_export import calendar_context
        file = self.upload()
        book = CuttingBook.objects.create(order=self.order, name='Shirt', sizes=['M'], rows=[{'color': 'Product', 'weight': '1', 'quantities': {'M': 10}}])
        bill = OrderBill.objects.create(order=self.order, date=self.today, quantity=10, total=500, expense_total=100, snapshot={})
        BillCommission.objects.create(bill=bill, staff=self.staff, product_name='Shirt', quantity=10, rate=2, amount=20)
        Transaction.objects.create(order=self.order, stage=self.stage, kind='payment', from_account=self.bank, to_account=self.staff.account, amount=100)
        Transaction.objects.create(order=self.order, kind='receipt', from_account=self.customer, to_account=self.bank, amount=50)
        self.assertEqual(self.post('order.trash', self.confirmation()).status_code, 400)
        Transaction.objects.create(order=self.order, kind='receipt', from_account=self.customer, to_account=self.bank, amount=450)
        before_balances = balances()
        stages = list(self.order.stages.values())
        payments = list(self.order.transactions.values())
        state = self.ok('order.trash', self.confirmation())
        self.order.refresh_from_db()
        self.assertTrue(self.order.archived)
        self.assertEqual(self.order.status, 'confirmed')
        self.assertEqual(self.order.deleted_by, 'owner')
        self.assertIsNotNone(self.order.deleted_at)
        self.assertEqual(state['summary']['active_orders'], 0)
        self.assertEqual(calendar_context(str(self.today)[:7], self.owner)['order_count'], 0)
        self.assertEqual(balances(), before_balances)
        self.assertEqual(list(self.order.stages.values()), stages)
        self.assertEqual(list(self.order.transactions.values()), payments)
        self.assertTrue(Path(file.file.path).exists())
        self.assertTrue(CuttingBook.objects.filter(pk=book.pk).exists())
        self.assertEqual(OrderBill.objects.get().total, Decimal('500'))
        self.assertEqual(BillCommission.objects.get().amount, Decimal('20'))
        row = next(r for r in state['recycle_bin'] if r['kind'] == 'order')
        self.assertTrue(row['can_delete'])
        self.client.force_login(self.worker)
        worker_state = self.client.get('/api/staff/state/').json()
        self.assertEqual(worker_state['orders'], [])
        self.assertEqual(len(worker_state['transactions']), 1)
        self.assertEqual(len(worker_state['commissions']), 1)
        self.assertEqual(self.client.get(f'/order-files/{file.pk}/').status_code, 403)
        self.assertEqual(self.client.get(f'/export/orders/{self.order.pk}/cutting/').status_code, 403)
        self.client.force_login(self.owner)
        response = self.client.get(f'/order-files/{file.pk}/')
        self.assertEqual(response.status_code, 200)
        response.close()
        self.ok('order.restore', {'id': self.order.pk})
        self.assertEqual(calendar_context(str(self.today)[:7], self.owner)['order_count'], 0)
        self.assertEqual(balances(), before_balances)
        self.assertEqual(list(self.order.stages.values()), stages)
        self.assertTrue(Path(file.file.path).exists())
        self.assertTrue({'trash', 'restore'} <= set(RecordChange.objects.filter(kind='order', record_id=self.order.pk).values_list('action', flat=True)))

    def test_deleted_order_cannot_be_changed_through_production_or_daybook(self):
        file = self.upload()
        bill = OrderBill.objects.create(order=self.order, date=self.today, quantity=1, total=100, expense_total=20, snapshot={})
        payment = Transaction.objects.create(order=self.order, stage=self.stage, kind='payment', from_account=self.bank, to_account=self.staff.account, amount=20)
        Transaction.objects.create(order=self.order, kind='receipt', from_account=self.customer, to_account=self.bank, amount=100)
        self.ok('order.trash', self.confirmation())
        before = balances()
        for action, data in [
            ('order.save', {'id': self.order.pk, 'title': 'Changed'}),
            ('order_stage.add', {'order': self.order.pk, 'name': 'Extra'}),
            ('order_stage.delete', {'id': self.stage.pk}),
            ('production_stage.save', {'id': self.stage.pk, 'state': 'active'}),
            ('order_file.delete', {'id': file.pk}),
            ('cutting.save', {'order': self.order.pk, 'name': 'New'}),
            ('stage_expense.save', {'stage': self.stage.pk}),
            ('costing.expenses', {'order': self.order.pk, 'selected': []}),
            ('bill.void', {'id': bill.pk, 'reason': 'Reverse test'}),
            ('bill.close', {'id': bill.pk, 'reason': 'Close test'}),
            ('transaction.void', {'id': payment.pk, 'reason': 'Reverse test'}),
            ('transaction.save', {'id': payment.pk, 'order': self.order.pk}),
            ('transaction.save', {'kind': 'payment', 'order': self.order.pk, 'date': str(self.today), 'amount': '5', 'from_account': self.bank.pk, 'to_account': self.staff.account_id, 'category': 'Other'}),
        ]:
            with self.subTest(action=action):
                response = self.post(action, data)
                self.assertEqual(response.status_code, 400, response.content[:800])
                self.assertIn('Restore', response.json()['error'])
        self.assertEqual(balances(), before)
        self.assertTrue(Path(file.file.path).exists())
        response = self.client.post(f'/api/orders/{self.order.pk}/files/', {
            'file': SimpleUploadedFile('new.txt', b'New data'), 'kind': 'media',
            'revision': Workspace.objects.get(pk=1).revision, 'request_id': str(uuid4())})
        self.assertEqual(response.status_code, 400)

    def test_permanent_delete_is_individual_confirmed_and_retry_safe(self):
        file = self.upload()
        path = Path(file.file.path)
        self.ok('order.trash', self.confirmation())
        self.ok('bin.empty')
        self.assertTrue(Order.objects.filter(pk=self.order.pk).exists())
        self.assertTrue(path.exists())
        self.assertEqual(self.post('order.delete', {'id': self.order.pk}).status_code, 400)
        key = uuid4()
        with self.captureOnCommitCallbacks(execute=True):
            self.ok('order.delete', self.confirmation(), key=key)
            self.assertTrue(path.exists(), 'Storage must survive until the database commit.')
        self.assertFalse(path.exists())
        self.assertFalse(Order.objects.filter(pk=self.order.pk).exists())
        self.assertFalse(OrderFile.objects.filter(pk=file.pk).exists())
        self.assertTrue(RecordChange.objects.filter(kind='order', record_id=self.order.pk, action='delete', actor='owner').exists())
        self.ok('order.delete', self.confirmation(), key=key)

    def test_failed_delete_rolls_back_order_file_audit_and_storage(self):
        file = self.upload()
        self.ok('order.trash', self.confirmation())
        with self.captureOnCommitCallbacks(execute=True):
            with patch('studio.views.snapshot', side_effect=ValidationError('Simulated rollback')):
                self.assertEqual(self.post('order.delete', self.confirmation()).status_code, 400)
        self.assertTrue(Order.objects.filter(pk=self.order.pk, archived=True).exists())
        self.assertTrue(OrderFile.objects.filter(pk=file.pk).exists())
        self.assertTrue(Path(file.file.path).exists())
        self.assertFalse(RecordChange.objects.filter(kind='order', record_id=self.order.pk, action='delete').exists())

    def test_old_bin_entries_preserve_reversals_and_require_financial_clearance(self):
        for history in ('payment', 'bill', 'legacy', 'cutting', 'stage-note', 'stage-work'):
            with self.subTest(history=history):
                order = Order.objects.create(title=history, customer=self.customer, due_on=self.today, pricing_mode='production', archived=True)
                seed_stages(order, self.owner)
                if history == 'payment':
                    Transaction.objects.create(order=order, kind='payment', from_account=self.bank, to_account=self.staff.account, amount=1, void=True)
                elif history == 'bill':
                    OrderBill.objects.create(order=order, date=self.today, quantity=1, total=1, expense_total=0, void=True)
                elif history == 'legacy':
                    order.quantity, order.unit_price, order.pricing_mode = 1, 10, 'legacy'
                    order.save()
                elif history == 'cutting':
                    CuttingBook.objects.create(order=order, name='Product')
                elif history == 'stage-note':
                    order.stages.filter(code='cutting').update(notes='Production record')
                else:
                    order.stages.filter(code='cutting').update(state='done')
                response = self.post('order.delete', {'id': order.pk, 'confirm_number': order.number, 'reason': 'Duplicate'})
                blocked = history in ('legacy', 'cutting')
                self.assertEqual(response.status_code, 400 if blocked else 200)
                self.assertEqual(Order.objects.filter(pk=order.pk).exists(), blocked)
                if history == 'payment':
                    self.assertTrue(Transaction.objects.filter(order_reference_id=order.pk, void=True).exists())
                if history == 'bill':
                    self.assertTrue(OrderBill.objects.filter(order_reference_id=order.pk, void=True).exists())

    def test_stage_history_remains_auditable_after_removing_cleared_order(self):
        self.ok('production_stage.save', {'id': self.stage.pk, 'state': 'active'})
        self.ok('production_stage.save', {'id': self.stage.pk, 'state': 'pending'})
        self.ok('order.trash', self.confirmation())
        self.ok('order.delete', self.confirmation())
        self.assertTrue(RecordChange.objects.filter(record_id=self.order.pk, action='production_stage.save').exists())

    def test_legacy_stage_updates_do_not_block_removing_empty_orders(self):
        self.ok('order_stage.save', {'id': self.stage.pk, 'state': 'active'})
        self.ok('order_stage.save', {'id': self.stage.pk, 'state': 'pending'})
        self.ok('order.trash', self.confirmation())
        self.ok('order.delete', self.confirmation())
        self.assertFalse(Order.objects.filter(pk=self.order.pk).exists())

    def test_confirmed_book_clear_keeps_expenses_and_financial_clearance_is_required(self):
        book = CuttingBook.objects.create(order=self.order, name='Shirt', sizes=['M'],
            rows=[{'color': 'Product', 'weight': '1', 'quantities': {'M': 5}}])
        QuantityChange.objects.create(book=book, stage=self.stage, delta=-1, reason='Torn')
        payment = Transaction.objects.create(order=self.order, stage=self.stage, cutting_book=book,
            kind='payment', from_account=self.bank, to_account=self.staff.account, amount=35)
        before = balances()
        self.assertEqual(self.post('order.trash', self.confirmation()).status_code, 400)
        data = {'order': self.order.pk, 'confirm_number': self.order.number}
        self.assertEqual(self.post('cutting.clear', {'order': self.order.pk}).status_code, 400)
        self.client.force_login(self.worker)
        self.assertEqual(self.post('cutting.clear', data, staff=True).status_code, 403)
        self.client.force_login(self.owner)
        self.ok('cutting.clear', data)
        payment.refresh_from_db()
        self.assertIsNone(payment.cutting_book_id)
        self.assertEqual(payment.order_id, self.order.pk)
        self.assertFalse(self.order.cutting_books.exists())
        self.assertEqual(self.post('order.trash', self.confirmation()).status_code, 400)
        self.ok('daybook.clear', {'keys': [f'transaction:{payment.pk}']})
        self.ok('order.trash', self.confirmation())
        self.ok('order.delete', self.confirmation())
        self.assertEqual(balances(), before)
        self.assertFalse(Order.objects.filter(pk=self.order.pk).exists())

    def test_fully_paid_order_can_be_removed_without_changing_any_ledger(self):
        self.ok('cutting.save', {'order': self.order.pk, 'name': 'Navy shirt', 'sizes': ['M'],
            'rows': [{'color': 'Product', 'weight': '1', 'quantities': {'M': 11}}]})
        book = self.order.cutting_books.get()
        self.ok('quantity.add', {'book': book.pk, 'stage': self.stage.pk, 'delta': -1, 'reason': 'Torn'})
        Transaction.objects.create(order=self.order, stage=self.stage, cutting_book=book,
            kind='payment', from_account=self.bank, to_account=self.staff.account, amount=100)
        self.order.costing_commissions = [{'staff': self.staff.pk, 'rate': '2.00'}]
        self.order.save()
        url = f'/export/orders/{self.order.pk}/report/'
        self.assertEqual(self.client.get(url).status_code, 400)
        state = self.ok('bill.apply', {'order': self.order.pk, 'date': str(self.today)})
        bill = self.order.bills.get()
        self.assertEqual(bill.total, Decimal('120'))
        self.assertTrue(state['orders'][0]['production_closed'])
        self.assertEqual(state['summary']['active_orders'], 0)
        self.assertEqual(state['orders'][0]['stage_name'], 'Payment due')
        self.assertEqual(self.post('cutting.clear', {'order': self.order.pk, 'confirm_number': self.order.number}).status_code, 400)
        self.assertEqual(self.post('order.trash', self.confirmation()).status_code, 400)
        self.client.force_login(self.worker)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.owner)
        receipt = {'order': self.order.pk, 'kind': 'receipt', 'from_account': self.customer.pk,
                   'to_account': self.bank.pk, 'date': str(self.today), 'category': 'Deposit', 'amount': '20'}
        state = self.ok('transaction.save', receipt)
        self.assertEqual(state['orders'][0]['production']['bill']['pending'], '100.00')
        self.ok('bill.close', {'id': bill.pk, 'write_off': True, 'reason': 'Adjustment'})
        self.assertEqual(self.post('order.trash', self.confirmation()).status_code, 400)
        self.ok('bill.reopen', {'id': bill.pk, 'reason': 'Collect balance'})
        state = self.ok('transaction.save', {**receipt, 'amount': '100'})
        self.assertEqual(state['orders'][0]['stage_name'], 'Closed')
        self.assertTrue(state['orders'][0]['production']['bill']['fully_paid'])
        self.assertEqual(self.client.get(url)['Content-Type'], 'application/pdf')
        before = balances()
        self.ok('order.trash', self.confirmation())
        after = self.ok('order.delete', self.confirmation())
        self.assertFalse(after['orders'])
        self.assertFalse(after['recycle_bin'])
        self.assertEqual(balances(), before)
        self.assertEqual(state['accounts'], after['accounts'])
        self.assertEqual(state['summary'], after['summary'])
        self.assertFalse(Order.objects.exists())
        self.assertFalse(QuantityChange.objects.exists())
        self.assertEqual(OrderReference.objects.get().number, self.order.number)
        self.assertEqual(BillCommission.objects.get().amount, Decimal('20'))
        self.assertEqual(Transaction.objects.filter(order_reference_id=self.order.pk).count(), 3)
        self.assertEqual(self.client.get(f'/export/bills/{bill.pk}/').status_code, 200)
        self.assertEqual(self.post('transaction.void', {'id': Transaction.objects.first().pk, 'reason': 'Test'}).status_code, 400)
        self.assertEqual(self.post('bill.void', {'id': bill.pk, 'reason': 'Test'}).status_code, 400)
        self.assertEqual(self.post('bill.close', {'id': bill.pk, 'reason': 'Test'}).status_code, 400)
        self.client.force_login(self.worker)
        worker_state = self.client.get('/api/staff/state/').json()
        self.assertFalse(worker_state['orders'])
        self.assertEqual(worker_state['commissions'][0]['amount'], '20.00')
