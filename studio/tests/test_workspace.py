import json
from decimal import Decimal
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from studio.models import Workspace, Account, Order, Transaction, Event, Staff, Activity
from studio.services import snapshot


class WorkspaceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('owner', password='A-test-password-438!')
        self.client.force_login(self.user)
        self.workspace = Workspace.objects.create(pk=1)
        self.bank = Account.objects.create(name='Bank', kind='company', opening_balance='1000.00')
        self.cash = Account.objects.create(name='Cash', kind='company')
        self.customer = Account.objects.create(name='Customer', kind='customer')
        self.supplier = Account.objects.create(name='Supplier', kind='supplier', opening_balance='-500.00')

    def post(self, action, data, **extra):
        body = {'action': action, 'data': data, 'revision': Workspace.objects.get(pk=1).revision,
                'request_id': str(uuid4()), 'month': '2026-11', **extra}
        return self.client.post('/api/action/', json.dumps(body), content_type='application/json')

    def order(self, **extra):
        values = {'title': 'Cotton tees', 'customer': self.customer.pk, 'quantity': '10', 'unit_price': '100.25',
                  'status': 'confirmed', 'placed_on': '2026-11-01', 'due_on': '2026-11-20', 'notes': '', **extra}
        response = self.post('order.save', values)
        self.assertEqual(response.status_code, 200, response.content)
        return Order.objects.latest('pk')

    def payment(self, **extra):
        return self.post('transaction.save', {'kind': 'receipt', 'date': '2026-11-03',
            'from_account': self.customer.pk, 'to_account': self.bank.pk, 'amount': '100.10',
            'category': 'Deposit', 'notes': '', 'reference': '', **extra})

    def balances(self):
        return {a['id']: a['balance'] for a in snapshot('2026-11')['accounts']}

    def test_authentication_required_and_csrf_enforced(self):
        self.client.logout()
        self.assertEqual(self.client.get('/').status_code, 302)
        self.assertEqual(self.client.get('/api/state/').status_code, 401)
        self.assertEqual(self.client.post('/api/action/').status_code, 401)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        self.assertEqual(csrf_client.post('/api/action/', '{}', content_type='application/json').status_code, 403)

    def test_pages_render_and_valid_month_is_read_only(self):
        for url in ['/', '/password/', '/api/state/?month=2026-11']:
            self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(Workspace.objects.get(pk=1).revision, 0)
        self.assertEqual(self.client.get('/api/state/?month=2026-13').status_code, 400)

    def test_order_posts_receivable_without_cash_income(self):
        self.order()
        self.assertEqual(self.balances()[self.customer.pk], '1002.50')
        self.assertEqual(snapshot('2026-11')['summary']['receipts'], '0.00')
        self.assertEqual(snapshot('2026-11')['summary']['balance'], '1000.00')

    def test_draft_and_cancelled_orders_do_not_post(self):
        for stage in ['draft', 'cancelled']:
            self.order(status=stage)
        self.assertEqual(self.balances()[self.customer.pk], '0.00')

    def test_exact_receipts_reduce_customer_and_increase_bank(self):
        order = self.order()
        self.assertEqual(self.payment(order=order.pk).status_code, 200)
        self.assertEqual(self.balances()[self.customer.pk], '902.40')
        self.assertEqual(self.balances()[self.bank.pk], '1100.10')
        self.assertEqual(snapshot('2026-11')['orders'][0]['pending'], '902.40')

    def test_payment_reduces_supplier_payable_and_tracks_order_cost(self):
        order = self.order()
        self.assertEqual(self.payment(kind='payment', from_account=self.bank.pk, to_account=self.supplier.pk, order=order.pk, amount='200.05').status_code, 200)
        self.assertEqual(self.balances()[self.supplier.pk], '-299.95')
        self.assertEqual(self.balances()[self.bank.pk], '799.95')
        self.assertEqual(snapshot('2026-11')['orders'][0]['cost'], '200.05')
        self.assertEqual(snapshot('2026-11')['orders'][0]['received'], '0.00')

    def test_transfer_is_cash_neutral_and_excluded_from_cash_flow(self):
        self.assertEqual(self.payment(kind='transfer', from_account=self.bank.pk, to_account=self.cash.pk).status_code, 200)
        summary = snapshot('2026-11')['summary']
        self.assertEqual((summary['balance'], summary['receipts'], summary['payments']), ('1000.00', '0.00', '0.00'))
        self.assertEqual(self.balances()[self.cash.pk], '100.10')

    def test_reverse_keeps_history_and_restores_balances(self):
        order = self.order()
        self.payment(order=order.pk)
        item = Transaction.objects.get()
        response = self.post('transaction.void', {'id': item.pk, 'reason': 'Incorrect bank reference'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Transaction.objects.get().void)
        self.assertEqual(self.balances()[self.bank.pk], '1000.00')
        self.assertEqual(snapshot('2026-11')['orders'][0]['pending'], '1002.50')
        self.assertEqual(self.post('transaction.void', {'id': item.pk, 'reason': 'Again'}).status_code, 400)

    def test_invalid_money_and_direction_are_atomic(self):
        for values in [{'amount': '-1'}, {'amount': '0'}, {'amount': '1.001'}, {'amount': 'NaN'},
                       {'to_account': self.customer.pk}, {'kind': 'payment'}, {'kind': 'transfer'}]:
            self.assertEqual(self.payment(**values).status_code, 400, values)
        self.assertEqual(Transaction.objects.count(), 0)
        self.assertEqual(Workspace.objects.get(pk=1).revision, 0)

    def test_stale_revision_does_not_write(self):
        self.payment()
        response = self.post('event.save', {'title': 'Not saved', 'date': '2026-11-03', 'kind': 'meeting'}, revision=0)
        self.assertEqual(response.status_code, 409)
        self.assertFalse(Event.objects.exists())

    def test_retry_same_request_does_not_duplicate(self):
        key = str(uuid4())
        body = {'kind': 'receipt', 'date': '2026-11-03', 'from_account': self.customer.pk,
                'to_account': self.bank.pk, 'amount': '100.10', 'category': 'General'}
        for _ in range(2):
            self.assertEqual(self.post('transaction.save', body, request_id=key, revision=0).status_code, 200)
        self.assertEqual(Transaction.objects.count(), 1)
        self.assertEqual(Workspace.objects.get(pk=1).revision, 1)
        self.assertEqual(self.post('transaction.save', {**body, 'amount': '1.00'}, request_id=key).status_code, 400)

    def test_receipts_cannot_exceed_order_or_use_wrong_customer(self):
        order = self.order()
        self.assertEqual(self.payment(order=order.pk, amount='1002.51').status_code, 400)
        self.assertEqual(self.payment(order=order.pk, from_account=self.supplier.pk).status_code, 400)
        self.assertEqual(self.payment(order=order.pk, date='2026-10-01').status_code, 400)

    def test_paid_orders_cannot_be_cancelled_or_reduced_below_received(self):
        order = self.order()
        self.payment(order=order.pk)
        values = {'id': order.pk, 'title': order.title, 'customer': self.customer.pk, 'quantity': 10,
                  'unit_price': '100.25', 'status': 'cancelled', 'placed_on': '2026-11-01', 'due_on': '2026-11-20'}
        self.assertEqual(self.post('order.save', values).status_code, 400)
        self.assertEqual(self.post('order.save', {**values, 'status': 'confirmed', 'unit_price': '1.00'}).status_code, 400)
        self.assertEqual(Order.objects.get().status, 'confirmed')

    def test_order_edit_recalculates_once(self):
        order = self.order()
        self.order(id=order.pk, quantity='20')
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(self.balances()[self.customer.pk], '2005.00')

    def test_staff_save_creates_linked_account_and_payments(self):
        self.user.is_superuser = True
        self.user.save(update_fields=["is_superuser"])
        response = self.post('staff.save', {'name': 'Tailor', 'username': 'tailor', 'new_password': 'Strong-test-pass-915!', 'password_confirm': 'Strong-test-pass-915!', 'role': 'Stitching', 'joined_on': '2026-11-01', 'salary': '20000'})
        self.assertEqual(response.status_code, 200, response.content)
        staff = Staff.objects.get()
        self.assertEqual(staff.account.kind, 'staff')
        self.assertEqual(self.payment(kind='payment', from_account=self.bank.pk, to_account=staff.account_id, amount='500.00').status_code, 200)
        self.assertEqual(snapshot('2026-11')['staff'][0]['paid'], '500.00')
        self.post('staff.archive', {'id': staff.pk})
        staff.account.refresh_from_db()
        self.assertTrue(staff.account.archived)
        self.assertEqual(self.payment(kind='payment', from_account=self.bank.pk, to_account=staff.account_id).status_code, 400)

    def test_calendar_complete_archive_and_restore(self):
        response = self.post('event.save', {'title': 'Salary day', 'date': '2027-01-05', 'kind': 'payment'})
        self.assertEqual(response.status_code, 200)
        item = Event.objects.get()
        self.post('event.complete', {'id': item.pk})
        self.assertTrue(Event.objects.get().completed)
        self.post('event.archive', {'id': item.pk})
        self.assertTrue(Event.objects.get().archived)
        self.post('event.archive', {'id': item.pk})
        self.assertFalse(Event.objects.get().archived)

    def test_archive_preserves_balances_and_blocks_active_customer_orders(self):
        self.order()
        self.assertEqual(self.post('account.archive', {'id': self.customer.pk}).status_code, 400)
        self.payment()
        before = self.balances()
        self.assertEqual(self.post('account.archive', {'id': self.bank.pk}).status_code, 200)
        self.assertEqual(self.balances(), before)

    def test_ledger_running_balance_matches_account(self):
        self.order()
        self.payment()
        self.payment(kind='payment', from_account=self.bank.pk, to_account=self.supplier.pk, amount='20.35')
        for row in snapshot('2026-11')['accounts']:
            if row['ledger']:
                self.assertEqual(row['ledger'][-1]['balance'], row['balance'])

    def test_backup_excludes_login_and_csv_escapes_formulas(self):
        self.payment(category='=SUM(1,2)')
        backup = self.client.get('/export/backup/')
        self.assertEqual(backup.status_code, 200)
        self.assertTrue(all(row['model'].startswith('studio.') for row in backup.json()))
        self.assertNotIn(b'A-test-password', backup.content)
        csv = self.client.get('/export/transactions/').content.decode('utf-8')
        self.assertIn("'=SUM(1,2)", csv)

    def test_setup_closed_after_first_user_and_settings_validated(self):
        self.client.logout()
        self.assertRedirects(self.client.get('/setup/'), '/login/', fetch_redirect_response=False)
        self.client.force_login(self.user)
        self.assertEqual(self.post('settings.save', {'company_name':'Flymen Factory','email':'bad'}).status_code, 400)
        self.assertEqual(self.post('settings.save', {'company_name':'Flymen Factory','email':'hello@example.com'}).status_code, 200)
        self.assertEqual(Workspace.objects.get(pk=1).company_name, 'Flymen Factory')


class SetupTests(TestCase):
    def test_first_run_creates_owner_and_two_empty_company_accounts(self):
        response = self.client.post('/setup/', {'username':'flymen-owner','password1':'Owner-Test-438-Strong!', 'password2':'Owner-Test-438-Strong!'})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(get_user_model().objects.get().is_superuser)
        self.assertEqual(Account.objects.filter(kind='company').count(), 2)
        self.assertEqual(self.client.get('/').status_code, 200)

    @override_settings(ALLOW_SETUP=False)
    def test_setup_can_be_disabled_for_hosting(self):
        self.assertRedirects(self.client.get('/setup/'), '/login/', fetch_redirect_response=False)
        self.assertEqual(self.client.get('/login/').status_code, 200)
