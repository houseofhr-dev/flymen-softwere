from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from studio.models import Account, Activity, Event, Staff, Transaction, Workspace
from .test_workspace import WorkspaceTests


class OwnerSettingsTests(TestCase):
    setUp = WorkspaceTests.setUp
    post = WorkspaceTests.post
    payment = WorkspaceTests.payment
    order = WorkspaceTests.order
    balances = WorkspaceTests.balances

    def profile(self, **extra):
        return self.post('profile.save', {'username': 'owner', 'first_name': 'Flymen',
            'last_name': 'Owner', 'email': 'owner@example.com', **extra})

    def test_profile_is_private_and_updates_only_signed_in_owner(self):
        other = get_user_model().objects.create_user('partner', email='partner@example.com')
        result = self.profile(id=other.pk)
        self.assertEqual(result.status_code, 200, result.content)
        self.user.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Flymen')
        self.assertEqual(other.first_name, '')
        state = self.client.get('/api/state/').json()
        self.assertEqual(state['profile']['email'], 'owner@example.com')
        self.assertNotIn('password', state['profile'])
        self.assertNotIn('partner@example.com', str(state))

    def test_username_change_requires_current_password_and_is_unique(self):
        self.assertEqual(self.profile(username='new-owner').status_code, 400)
        self.assertEqual(self.profile(username='new-owner', current_password='wrong').status_code, 400)
        get_user_model().objects.create_user('taken')
        self.assertEqual(self.profile(username='taken', current_password='A-test-password-438!').status_code, 400)
        response = self.profile(username='new-owner', current_password='A-test-password-438!')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.client.get('/api/state/').json()['profile']['username'], 'new-owner')
        self.assertNotIn('current_password', response.content.decode())
        self.client.logout()
        self.assertTrue(self.client.login(username='new-owner', password='A-test-password-438!'))

    def test_invalid_profile_does_not_change_records(self):
        self.assertEqual(self.profile(email='invalid').status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, '')
        self.assertEqual(Workspace.objects.get(pk=1).revision, 0)

    def test_password_change_keeps_current_session_and_invalidates_other_sessions(self):
        other_session = Client()
        other_session.force_login(self.user)
        data = {'old_password': 'wrong', 'new_password1': 'A-new-strong-password-736!', 'new_password2': 'A-new-strong-password-736!'}
        self.assertEqual(self.client.post('/password/', data).status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('A-test-password-438!'))
        response = self.client.post('/password/', {**data, 'old_password': 'A-test-password-438!'})
        self.assertRedirects(response, '/#profile', fetch_redirect_response=False)
        self.assertEqual(self.client.get('/api/state/').status_code, 200)
        self.assertEqual(other_session.get('/api/state/').status_code, 401)
        self.assertContains(self.client.get('/'), 'Your password has been updated.')

    def test_delete_and_clear_activity_do_not_change_finances(self):
        self.payment()
        before = self.balances()
        first = Activity.objects.first()
        self.assertEqual(self.post('activity.delete', {'id': first.pk}).status_code, 200)
        self.assertFalse(Activity.objects.exists())
        Activity.objects.bulk_create([Activity(description=f'Item {i}', actor='owner') for i in range(105)])
        self.assertEqual(len(self.client.get('/api/state/').json()['activity']), 100)
        self.assertEqual(self.post('activity.clear', {}).status_code, 200)
        self.assertFalse(Activity.objects.exists())
        self.assertEqual(Transaction.objects.count(), 1)
        self.assertEqual(self.balances(), before)

    def test_stale_activity_clear_is_rejected(self):
        self.payment()
        self.assertEqual(self.post('activity.clear', {}, revision=0).status_code, 409)
        self.assertTrue(Activity.objects.exists())

    def test_event_bin_restore_delete_and_edit_protection(self):
        event = Event.objects.create(title='Delivery', date='2026-11-22')
        self.assertEqual(self.post('event.delete', {'id': event.pk}).status_code, 400)
        self.assertEqual(self.post('event.trash', {'id': event.pk}).status_code, 200)
        rows = self.client.get('/api/state/').json()['recycle_bin']
        self.assertEqual(rows[0]['name'], 'Delivery')
        self.assertTrue(rows[0]['can_delete'])
        self.assertEqual(self.post('event.complete', {'id': event.pk}).status_code, 400)
        self.assertEqual(self.post('event.save', {'id': event.pk, 'title': 'Changed', 'date': '2026-11-23', 'kind': 'reminder'}).status_code, 400)
        self.assertEqual(self.post('event.restore', {'id': event.pk}).status_code, 200)
        self.assertFalse(Event.objects.get().archived)
        self.post('event.trash', {'id': event.pk})
        self.assertEqual(self.post('event.delete', {'id': event.pk}).status_code, 200)
        self.assertFalse(Event.objects.exists())

    def test_bin_preserves_accounts_with_financial_history_even_after_reversal(self):
        self.payment()
        item = Transaction.objects.get()
        self.post('transaction.void', {'id': item.pk, 'reason': 'Correction'})
        self.post('account.trash', {'id': self.customer.pk})
        self.assertEqual(self.post('account.delete', {'id': self.customer.pk}).status_code, 400)
        row = next(r for r in self.client.get('/api/state/').json()['recycle_bin'] if r['id'] == self.customer.pk)
        self.assertFalse(row['can_delete'])
        self.assertTrue(Account.objects.filter(pk=self.customer.pk).exists())

    def test_bin_preserves_opening_balances_and_order_history(self):
        self.post('account.trash', {'id': self.supplier.pk})
        self.assertEqual(self.post('account.delete', {'id': self.supplier.pk}).status_code, 400)
        self.order(status='delivered')
        self.post('account.trash', {'id': self.customer.pk})
        self.assertEqual(self.post('account.delete', {'id': self.customer.pk}).status_code, 400)

    def test_staff_and_account_are_recycled_restored_and_deleted_together(self):
        self.user.is_superuser = True
        self.user.save(update_fields=["is_superuser"])
        self.post('staff.save', {'name': 'Tailor', 'username': 'tailor', 'new_password': 'Strong-test-pass-915!', 'password_confirm': 'Strong-test-pass-915!', 'role': 'Stitching', 'joined_on': '2026-11-01', 'salary': '10000'})
        staff = Staff.objects.get()
        account_id = staff.account_id
        self.post('staff.trash', {'id': staff.pk})
        rows = self.client.get('/api/state/').json()['recycle_bin']
        self.assertEqual([(r['kind'], r['id']) for r in rows], [('staff', staff.pk)])
        self.post('staff.restore', {'id': staff.pk})
        self.assertFalse(Account.objects.get(pk=account_id).archived)
        self.post('account.trash', {'id': account_id})
        self.assertTrue(Staff.objects.get().archived)
        self.assertEqual(self.post('staff.delete', {'id': staff.pk}).status_code, 200)
        self.assertFalse(Staff.objects.exists())
        self.assertFalse(Account.objects.filter(pk=account_id).exists())

    def test_empty_bin_removes_eligible_records_and_retains_protected(self):
        self.post('account.trash', {'id': self.bank.pk})
        self.post('account.trash', {'id': self.cash.pk})
        event = Event.objects.create(title='Old reminder', date='2026-11-22', archived=True)
        self.assertEqual(self.post('bin.empty', {}).status_code, 200)
        self.assertFalse(Account.objects.filter(pk=self.cash.pk).exists())
        self.assertFalse(Event.objects.filter(pk=event.pk).exists())
        self.assertTrue(Account.objects.filter(pk=self.bank.pk).exists())
        self.assertEqual(len(self.client.get('/api/state/').json()['recycle_bin']), 1)
