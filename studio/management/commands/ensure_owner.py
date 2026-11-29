"""Optional first-install owner; never reset imported or existing logins."""
import os
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from studio.models import Workspace, Account, Activity


class Command(BaseCommand):
    help = 'Verify an active owner, or bootstrap an empty database from APP_ADMIN_USERNAME/PASSWORD.'

    def handle(self, *args, **options):
        User = get_user_model()
        with transaction.atomic():
            workspace, _ = Workspace.objects.get_or_create(pk=1)
            Workspace.objects.select_for_update().get(pk=workspace.pk)
            if User.objects.filter(is_active=True, is_superuser=True).exists():
                self.stdout.write('Existing owner retained; login details unchanged.')
                return
            if User.objects.exists():
                raise CommandError('No active superuser. Restore an existing owner from a trusted local shell.')
            username = os.environ.get('APP_ADMIN_USERNAME', '').strip()
            password = os.environ.get('APP_ADMIN_PASSWORD', '')
            if not username or not password:
                raise CommandError('Import existing users, or set APP_ADMIN_USERNAME and APP_ADMIN_PASSWORD for the first install.')
            user = User(username=username, is_staff=True, is_superuser=True)
            try:
                user.full_clean(exclude=['password'])
                validate_password(password, user)
            except ValidationError as error:
                raise CommandError(' '.join(error.messages)) from None
            user.set_password(password)
            user.save()
            Account.objects.get_or_create(name='Business bank', defaults={'kind': 'company'})
            Account.objects.get_or_create(name='Cash in hand', defaults={'kind': 'company'})
            Activity.objects.create(actor=user.username, description='Flymen workspace created')
        self.stdout.write(self.style.SUCCESS('Initial owner created.'))
