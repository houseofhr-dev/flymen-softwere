from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from studio.models import OwnerPreference, Workspace
from . import test_workspace


class OwnerManagementTests(TestCase):
    post = test_workspace.WorkspaceTests.post

    def setUp(self):
        test_workspace.WorkspaceTests.setUp(self)
        self.user.is_superuser = self.user.is_staff = True
        self.user.save(update_fields=['is_superuser', 'is_staff'])

    def owner(self, **extra):
        return self.post('owner.save', {'username': 'partner', 'first_name': 'Partner',
            'last_name': '', 'email': 'partner@example.com', 'role': 'owner', 'access': 'active',
            'new_password': 'A-second-strong-password-739!',
            'password_confirm': 'A-second-strong-password-739!', **extra})

    def test_superuser_creates_owner_with_hashed_password(self):
        response = self.owner()
        self.assertEqual(response.status_code, 200, response.content)
        partner = get_user_model().objects.get(username='partner')
        self.assertFalse(partner.is_superuser)
        self.assertTrue(partner.is_active)
        self.assertTrue(partner.check_password('A-second-strong-password-739!'))
        self.assertNotIn('password', str(response.json()['state']['owners']))
        other = Client()
        self.assertTrue(other.login(username='partner', password='A-second-strong-password-739!'))
        self.assertEqual(other.get('/api/state/').status_code, 200)

    def test_regular_owner_cannot_create_edit_delete_or_list_owners(self):
        self.owner()
        partner = get_user_model().objects.get(username='partner')
        self.client.force_login(partner)
        self.assertEqual(self.client.get('/api/state/').json()['owners'], [])
        self.assertEqual(self.owner(username='intruder').status_code, 403)
        self.assertEqual(self.owner(id=self.user.pk).status_code, 403)
        self.assertEqual(self.post('owner.delete', {'id': self.user.pk}).status_code, 403)
        self.assertEqual(get_user_model().objects.count(), 2)

    def test_create_validates_unique_username_password_and_confirmation(self):
        self.assertEqual(self.owner(new_password='', password_confirm='').status_code, 400)
        self.assertEqual(self.owner(new_password='12345678', password_confirm='12345678').status_code, 400)
        self.assertEqual(self.owner(password_confirm='different').status_code, 400)
        self.assertEqual(self.owner(username=self.user.username).status_code, 400)
        self.assertEqual(get_user_model().objects.count(), 1)
        self.assertEqual(Workspace.objects.get(pk=1).revision, 0)

    def test_last_owner_cannot_be_removed_disabled_or_demoted(self):
        self.assertEqual(self.post('owner.delete', {'id': self.user.pk}).status_code, 400)
        common = {'id': self.user.pk, 'username': self.user.username, 'new_password': '', 'password_confirm': ''}
        self.assertEqual(self.owner(**common, access='disabled', role='superuser').status_code, 400)
        self.assertEqual(self.owner(**common, role='owner').status_code, 400)
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active and self.user.is_superuser)
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_last_superuser_is_protected_when_other_owners_exist(self):
        self.owner()
        response = self.owner(id=self.user.pk, username=self.user.username,
            role='owner', new_password='', password_confirm='')
        self.assertEqual(response.status_code, 400)
        self.assertIn('superuser', response.json()['error'])

    def test_superuser_edits_promotes_disables_and_removes_other_owner(self):
        self.owner()
        partner = get_user_model().objects.get(username='partner')
        self.assertEqual(self.owner(id=partner.pk, first_name='Updated', role='superuser', new_password='', password_confirm='').status_code, 200)
        partner.refresh_from_db()
        self.assertEqual(partner.first_name, 'Updated')
        self.assertTrue(partner.is_superuser)
        self.assertEqual(self.owner(id=partner.pk, role='superuser', access='disabled', new_password='', password_confirm='').status_code, 200)
        partner.refresh_from_db()
        self.assertFalse(partner.is_active)
        self.assertEqual(self.post('owner.delete', {'id': partner.pk}).status_code, 200)
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_password_reset_invalidates_other_owner_session(self):
        self.owner()
        partner = get_user_model().objects.get(username='partner')
        other = Client()
        other.force_login(partner)
        password = 'Fresh-random-password!2839'
        self.assertEqual(self.owner(id=partner.pk, new_password=password, password_confirm=password).status_code, 200)
        self.assertEqual(other.get('/api/state/').status_code, 401)
        self.assertTrue(other.login(username='partner', password=password))

    def test_own_credentials_need_current_password_and_demotion_updates_permissions(self):
        self.owner(role='superuser')
        common = {'id': self.user.pk, 'username': 'renamed', 'new_password': '', 'password_confirm': '', 'role': 'superuser'}
        self.assertEqual(self.owner(**common).status_code, 400)
        self.assertEqual(self.owner(**common, current_password='A-test-password-438!').status_code, 200)
        self.assertEqual(self.client.get('/api/state/').json()['profile']['username'], 'renamed')
        response = self.owner(**{**common, 'role': 'owner'})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(response.json()['state']['profile']['is_superuser'])
        self.assertEqual(response.json()['state']['owners'], [])

    def test_stale_owner_change_is_rejected(self):
        self.owner()
        partner = get_user_model().objects.get(username='partner')
        self.assertEqual(self.post('owner.delete', {'id': partner.pk}, revision=0).status_code, 409)
        self.assertTrue(get_user_model().objects.filter(pk=partner.pk).exists())

    def test_appearance_is_per_owner_and_applied_before_page_load(self):
        response = self.post('preferences.save', {'theme': 'dark', 'interface_size': 'large'})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.cookies['flymen_theme'].value, 'dark')
        self.assertContains(self.client.get('/'), 'data-theme="dark" data-size="large"')
        self.assertContains(self.client.get('/password/'), 'data-theme="dark" data-size="large"')
        self.owner()
        partner = get_user_model().objects.get(username='partner')
        self.client.force_login(partner)
        self.assertEqual(self.client.get('/api/state/').json()['preferences'], {'theme': 'light', 'interface_size': 'small', 'accent': 'blue'})
        self.assertContains(self.client.get('/'), 'data-theme="light" data-size="small"')
        self.assertEqual(OwnerPreference.objects.count(), 1)

    def test_appearance_rejects_invalid_values_and_survives_reload(self):
        self.assertEqual(self.post('preferences.save', {'theme': 'glass', 'interface_size': 'huge'}).status_code, 400)
        self.assertFalse(OwnerPreference.objects.exists())
        for size in ['small', 'standard', 'large']:
            self.assertEqual(self.post('preferences.save', {'theme': 'dark', 'interface_size': size}).status_code, 200)
            self.assertEqual(self.client.get('/api/state/').json()['preferences']['interface_size'], size)
        backup = self.client.get('/export/backup/').json()
        self.assertFalse(any(r['model'] in ('auth.user', 'studio.ownerpreference') for r in backup))
