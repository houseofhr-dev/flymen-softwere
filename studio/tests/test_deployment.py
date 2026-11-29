import io
import os
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from studio.models import Account


class DeploymentTests(TestCase):
    @patch.dict(os.environ, {'APP_ADMIN_USERNAME': 'initial-owner', 'APP_ADMIN_PASSWORD': 'Only-for-tests-pass-8392!'})
    def test_bootstrap_is_once_only_and_preserves_existing_password(self):
        call_command('ensure_owner', stdout=io.StringIO())
        user = get_user_model().objects.get()
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.check_password('Only-for-tests-pass-8392!'))
        self.assertEqual(Account.objects.count(), 2)
        user.username = 'renamed-owner'
        user.set_password('Updated-password-18289!')
        user.save()
        call_command('ensure_owner', stdout=io.StringIO())
        user.refresh_from_db()
        self.assertEqual(user.username, 'renamed-owner')
        self.assertTrue(user.check_password('Updated-password-18289!'))
        self.assertEqual(get_user_model().objects.count(), 1)

    @patch.dict(os.environ, {'APP_ADMIN_USERNAME': 'owner', 'APP_ADMIN_PASSWORD': 'Only-for-tests-pass-8392!'})
    def test_existing_non_superuser_cannot_be_overwritten_at_startup(self):
        get_user_model().objects.create_user('owner')
        with self.assertRaises(CommandError):
            call_command('ensure_owner', stdout=io.StringIO())
        self.assertFalse(get_user_model().objects.get().is_superuser)

    @patch.dict(os.environ, {'APP_ADMIN_USERNAME': '', 'APP_ADMIN_PASSWORD': ''})
    def test_missing_initial_credentials_fail_without_creating_users(self):
        with self.assertRaises(CommandError):
            call_command('ensure_owner', stdout=io.StringIO())
        self.assertFalse(get_user_model().objects.exists())

    @override_settings(SECURE_SSL_REDIRECT=True, SECURE_REDIRECT_EXEMPT=[r'^healthz/$'])
    def test_health_is_anonymous_and_login_still_requires_https(self):
        self.assertEqual(self.client.get('/healthz/').json(), {'status': 'ok'})
        self.assertEqual(self.client.get('/login/').status_code, 301)
