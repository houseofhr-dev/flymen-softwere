from decimal import Decimal
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import TestCase, TransactionTestCase
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone
from studio.models import Account, Staff, Workspace, Order, CuttingBook, Transaction, BillCommission, OrderBill, OwnerPreference
from studio.orders import seed_stages
from studio.daybook import balances
from studio.production import pricing


class CreditCostingThemeTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user('owner')
        self.worker = User.objects.create_user('worker')
        self.bank = Account.objects.create(name='Bank', kind='company', opening_balance=1000)
        self.supplier = Account.objects.create(name='Supplier', kind='supplier')
        self.customer = Account.objects.create(name='Buyer', kind='customer')
        self.staff = Staff.objects.create(account=Account.objects.create(name='Staff', kind='staff'), user=self.worker, role='Follow-up')
        self.today = timezone.localdate()
        self.order = Order.objects.create(title='Two shirts', customer=self.customer, due_on=self.today, pricing_mode='production')
        self.order.assigned_staff.add(self.staff)
        seed_stages(self.order, self.owner)
        self.stage = self.order.stages.get(code='cutting')
        Workspace.objects.get_or_create(pk=1)
        self.client.force_login(self.owner)

    def post(self, action, data, staff=False):
        return self.client.post('/api/staff/action/' if staff else '/api/action/', {
            'action': action, 'data': data, 'request_id': str(uuid4()), 'revision': Workspace.objects.get(pk=1).revision}, content_type='application/json')

    def ok(self, action, data, staff=False):
        response = self.post(action, data, staff)
        self.assertEqual(response.status_code, 200, response.content[:1500])
        return response.json()['state']

    def credit(self, amount='190', **extra):
        return {'kind': 'credit', 'date': str(self.today), 'to_account': self.supplier.pk, 'amount': amount, 'category': 'Fabric', 'order': self.order.pk, **extra}

    def products(self):
        for name, count in [('T-shirt A', 45), ('T-shirt B', 50)]:
            CuttingBook.objects.create(order=self.order, name=name, sizes=['M'], rows=[{'color': 'Product', 'weight': '1', 'quantities': {'M': count}}], extras=[{'label': 'Old profit', 'mode': 'fixed', 'amount': '999.00'}])

    def test_credit_has_only_a_payable_and_cash_flow_stays_unchanged(self):
        state = self.ok('transaction.save', self.credit())
        item = Transaction.objects.get()
        self.assertIsNone(item.from_account_id)
        self.assertEqual((item.affect_from, item.affect_to), (False, True))
        self.assertEqual(balances()[self.bank.pk], Decimal('1000'))
        self.assertEqual(balances()[self.supplier.pk], Decimal('-190'))
        self.assertEqual((state['summary']['payments'], state['summary']['receipts']), ('0.00', '0.00'))
        row = next(r for r in state['daybook'] if r['id'] == item.pk)
        self.assertTrue(row['non_cash'])
        self.assertEqual(row['account_ids'], [self.supplier.pk])
        self.assertEqual(item.posting_balances, {'to': {'before': '0.00', 'after': '-190.00'}})
        self.ok('transaction.save', {'kind': 'payment', 'date': str(self.today), 'from_account': self.bank.pk, 'to_account': self.supplier.pk, 'amount': '190', 'category': 'Settle supplier'})
        self.assertEqual(balances()[self.supplier.pk], Decimal('0'))
        self.assertEqual(balances()[self.bank.pk], Decimal('810'))
        self.ok('transaction.void', {'id': item.pk, 'reason': 'Supplier cancelled invoice'})
        self.assertEqual(balances()[self.supplier.pk], Decimal('190'))
        self.assertEqual(balances()[self.bank.pk], Decimal('810'))
        self.assertEqual(self.client.get('/export/daybook/?format=csv&kind=credit').status_code, 200)
        self.assertEqual(self.client.get('/export/daybook/?kind=credit').status_code, 200)
        self.assertEqual(self.client.get('/export/transactions/').status_code, 200)

    def test_edit_switches_credit_and_cash_without_duplicate_postings(self):
        self.ok('transaction.save', self.credit())
        item = Transaction.objects.get()
        self.ok('transaction.save', self.credit('250', id=item.pk))
        self.assertEqual(balances()[self.supplier.pk], Decimal('-250'))
        self.ok('transaction.save', self.credit('100', id=item.pk, kind='payment', payment_mode='cash', from_account=self.bank.pk))
        self.assertEqual((balances()[self.bank.pk], balances()[self.supplier.pk]), (Decimal('900'), Decimal('100')))
        self.ok('transaction.save', self.credit('80', id=item.pk, kind='payment', payment_mode='credit', from_account=self.bank.pk))
        self.assertEqual((balances()[self.bank.pk], balances()[self.supplier.pk]), (Decimal('1000'), Decimal('-80')))
        item.refresh_from_db()
        self.assertIsNone(item.from_account_id)
        self.assertEqual(item.revisions.count(), 3)
        self.assertEqual(self.post('transaction.save', self.credit(kind='payment')).status_code, 400)
        self.assertEqual(self.post('transaction.save', self.credit(to_account=self.bank.pk)).status_code, 400)
        self.ok('transaction_tag.save', {'name': 'Skip', 'balance_rule': 'skip-both'})
        self.assertEqual(self.post('transaction.save', self.credit(tags=['Skip'])).status_code, 400)

    def test_order_wide_commission_and_profit_use_all_final_pieces_once(self):
        self.products()
        self.ok('transaction.save', self.credit('950'))
        state = self.ok('costing.save', {'order': self.order.pk, 'extras': [{'label': 'Profit', 'mode': 'per_piece', 'amount': '5'}], 'commissions': [{'staff': self.staff.pk, 'rate': '2'}]})
        p = state['orders'][0]['production']['pricing']
        self.assertEqual((p['quantity'], p['commission_total'], p['extras_total'], p['total']), (95, '190.00', '475.00', '1615.00'))
        self.assertEqual([r['commission_total'] for r in p['lines']], ['90.00', '100.00'])
        self.assertEqual([r['amount'] for r in p['lines']], ['765.00', '850.00'])
        self.assertEqual(balances()[self.staff.account_id], Decimal('0'))
        self.ok('bill.apply', {'order': self.order.pk, 'date': str(self.today)})
        self.assertEqual(sum(BillCommission.objects.values_list('amount', flat=True)), Decimal('190'))
        self.assertEqual(balances()[self.staff.account_id], Decimal('-190'))
        self.assertEqual(balances()[self.customer.pk], Decimal('1615'))
        self.assertEqual(self.post('costing.save', {'order': self.order.pk, 'extras': [], 'commissions': []}).status_code, 400)
        self.assertEqual(OrderBill.objects.get().snapshot['commission_total'], '190.00')

    def test_order_rates_follow_quantity_changes_and_new_products(self):
        self.products()
        self.ok('costing.save', {'order': self.order.pk, 'extras': [{'label': 'Profit', 'mode': 'per_piece', 'amount': '3'}], 'commissions': [{'staff': self.staff.pk, 'rate': '2'}]})
        book = self.order.cutting_books.first()
        self.ok('quantity.add', {'stage': self.stage.pk, 'book': book.pk, 'delta': -5, 'reason': 'Damaged pieces'})
        CuttingBook.objects.create(order=self.order, name='T-shirt C', sizes=['M'], rows=[{'color': 'Product', 'weight': '1', 'quantities': {'M': 10}}])
        self.order.refresh_from_db()
        p = pricing(self.order)
        self.assertEqual((p['quantity'], p['commission_total'], p['extras_total']), (100, '200.00', '300.00'))
        self.assertEqual(self.post('order_stage.delete', {'id': self.order.stages.get(code='costing').pk}).status_code, 400)
        self.assertEqual(self.post('costing.save', {'order': self.order.pk, 'extras': [{'label': 'Wrong', 'mode': 'fixed', 'amount': '10'}]}).status_code, 400)

    def test_staff_credit_is_scoped_and_does_not_count_as_received_cash(self):
        self.client.force_login(self.worker)
        data = {'stage': self.stage.pk, 'payment_mode': 'credit', 'kind': 'other', 'date': str(self.today), 'to_account': self.staff.account_id, 'amount': '40', 'notes': 'Work on credit'}
        state = self.ok('stage_expense.save', data, staff=True)
        self.assertEqual(state['summary']['received'], '0.00')
        self.assertEqual(state['transactions'][0]['direction'], 'owed')
        self.assertNotIn('accounts', state)
        self.assertEqual(self.post('costing.save', {'order': self.order.pk, 'extras': [], 'commissions': []}, staff=True).status_code, 403)
        self.order.archived = True
        self.order.save()
        self.assertEqual(self.post('stage_expense.save', data, staff=True).status_code, 403)

    def test_colour_preferences_are_validated_persisted_and_user_specific(self):
        for accent in ('blue', 'emerald', 'violet', 'amber', 'rose', 'neutral'):
            state = self.ok('preferences.save', {'theme': 'dark', 'interface_size': 'small', 'accent': accent})
            self.assertEqual(state['preferences']['accent'], accent)
            self.assertContains(self.client.get('/'), f'data-accent="{accent}"')
        self.assertEqual(self.post('preferences.save', {'theme': 'light', 'interface_size': 'small', 'accent': 'invalid'}).status_code, 400)
        self.client.force_login(self.worker)
        self.assertEqual(self.client.get('/api/staff/state/').json()['preferences']['accent'], 'blue')
        self.assertEqual(OwnerPreference.objects.get(user=self.owner).accent, 'neutral')


class CreditConversionMigrationTests(TransactionTestCase):
    def test_conversion_keeps_original_postings_and_does_not_rewrite_bills(self):
        before = [('studio', '0014_order_recycle_bin')]
        after = [('studio', '0015_credit_payables_order_costing_themes')]
        executor = MigrationExecutor(connection)
        executor.migrate(before)
        try:
            apps = executor.loader.project_state(before).apps
            Account = apps.get_model('studio', 'Account')
            Transaction = apps.get_model('studio', 'Transaction')
            Order = apps.get_model('studio', 'Order')
            Bill = apps.get_model('studio', 'OrderBill')
            bank = Account.objects.create(name='Bank', kind='company', opening_balance=1000)
            supplier = Account.objects.create(name='Supplier', kind='supplier')
            order = Order.objects.create(title='Historical', customer=supplier, due_on=timezone.localdate(), pricing_mode='production')
            bill = Bill.objects.create(order=order, date=timezone.localdate(), quantity=1, expense_total=25, total=30, snapshot={'total': '30.00'})
            ids = []
            for void in (False, True):
                row = Transaction.objects.create(kind='payment', payment_mode='credit', from_account=bank, to_account=supplier, amount=25, order=order, void=void, posting_balances={'from': {'before': '1000', 'after': '975'}})
                ids.append(row.pk)
            executor = MigrationExecutor(connection)
            executor.migrate(after)
            apps = executor.loader.project_state(after).apps
            for row in apps.get_model('studio', 'Transaction').objects.filter(pk__in=ids):
                self.assertEqual(row.kind, 'credit')
                self.assertIsNone(row.from_account_id)
                self.assertFalse(row.affect_from)
                self.assertTrue(row.affect_to)
                self.assertEqual(row.posting_balances, {})
                original = apps.get_model('studio', 'TransactionRevision').objects.get(transaction_id=row.pk).snapshot
                self.assertEqual(original['from_account'], bank.pk)
                self.assertEqual(original['kind'], 'payment')
                self.assertEqual(original['void'], row.void)
                self.assertEqual(original['posting_balances']['from']['after'], '975')
            saved_bill = apps.get_model('studio', 'OrderBill').objects.get(pk=bill.pk)
            self.assertEqual(saved_bill.snapshot, {'total': '30.00'})
            self.assertEqual(saved_bill.total, Decimal('30'))
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
        # The ledger uses current models, so check it after restoring the latest schema.
        self.assertEqual(balances()[bank.pk], Decimal('1000'))
        self.assertEqual(balances()[supplier.pk], Decimal('5'))
        current_order = executor.loader.project_state().apps.get_model('studio', 'Order')
        self.assertIsNone(current_order.objects.get(pk=order.pk).selling_price_override)
