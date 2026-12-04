"""One-time, non-destructive SQLite-to-PostgreSQL transfer, including login hashes."""
import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files import File
from django.core.files.storage import default_storage
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from studio.models import StageDefinition


def digest(handle):
    value = hashlib.sha256()
    for chunk in iter(lambda: handle.read(1024 * 1024), b''):
        value.update(chunk)
    return value.hexdigest()


def assert_empty():
    for model in [*apps.get_app_config('studio').get_models(), get_user_model(), apps.get_model('auth', 'Group')]:
        if model is StageDefinition:
            rows = list(model.objects.values_list('code', 'name', 'position', 'archived'))
            if rows and set(rows) != {('cutting', 'Cutting', 1, False), (None, 'Stitching', 2, False), (None, 'Printing', 3, False), ('costing', 'Costing', 4, False), ('billing', 'Billing', 5, False)}:
                raise CommandError('Destination contains edited stages; refusing to replace this workspace.')
        elif model.objects.exists():
            raise CommandError('Destination is not empty; refusing to replace existing data.')


class Command(BaseCommand):
    help = 'Preview, then optionally copy a local SQLite workspace into an EMPTY PostgreSQL database.'

    def add_arguments(self, parser):
        parser.add_argument('source', type=Path)
        parser.add_argument('--media-root', type=Path, default=settings.BASE_DIR / 'private_uploads')
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        if connection.vendor != 'postgresql':
            raise CommandError('Select the destination PostgreSQL configuration using FLYMEN_ENV_FILE.')
        source = options['source'].resolve()
        if not source.is_file():
            raise CommandError('Source SQLite database does not exist.')
        assert_empty()
        folder = settings.BASE_DIR / 'backups' / ('before-neon-' + datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
        folder.mkdir(parents=True, mode=0o700)
        snapshot = folder / 'workspace.sqlite3'
        # sqlite backup includes committed WAL data and does not alter the source.
        with sqlite3.connect(source.as_uri() + '?mode=ro', uri=True) as original, sqlite3.connect(snapshot) as backup:
            original.backup(backup)
        snapshot.chmod(0o600)
        env = {**os.environ, 'FLYMEN_ENV_FILE': '', 'DATABASE_URL': '', 'MEDIA_BACKEND': 'local',
               'DJANGO_SETTINGS_MODULE': 'flymen.settings', 'DJANGO_DEBUG': '1', 'FLYMEN_DATABASE': str(snapshot)}
        env.pop('RENDER', None)
        check = subprocess.run([sys.executable, 'manage.py', 'migrate', '--check'], cwd=settings.BASE_DIR,
                               env=env, capture_output=True)
        if check.returncode:
            raise CommandError('Apply the current migrations to the source SQLite database before importing.')
        fixture = folder / 'workspace.json'
        with fixture.open('x') as handle:
            fixture.chmod(0o600)
            result = subprocess.run([sys.executable, 'manage.py', 'dumpdata', 'auth.user', 'auth.group', 'studio',
                                     '--natural-foreign'], cwd=settings.BASE_DIR, env=env, stdout=handle, stderr=subprocess.PIPE)
        if result.returncode:
            raise CommandError('Could not export the source. Its private backup has been preserved.')
        records = json.loads(fixture.read_text())
        counts = Counter(row['model'] for row in records)
        self.stdout.write('Source records: ' + json.dumps(dict(sorted(counts.items()))))
        self.stdout.write('Private backup: ' + str(folder.relative_to(settings.BASE_DIR)))
        owners = [r for r in records if r['model'] == 'auth.user' and r['fields']['is_superuser'] and r['fields']['is_active']]
        if not owners:
            raise CommandError('Source must contain at least one active superuser owner.')
        media_root = options['media_root'].resolve()
        files = []
        for row in records:
            if row['model'] != 'studio.orderfile':
                continue
            name = row['fields']['file']
            path = (media_root / name).resolve()
            if not path.is_relative_to(media_root) or not path.is_file():
                raise CommandError('A referenced order file is missing from the local media folder.')
            files.append((name, path))
        if not options['apply']:
            self.stdout.write('Preview only. Add --apply to transfer into this empty destination.')
            return
        uploaded = []
        try:
            for name, path in files:
                with path.open('rb') as handle:
                    local_hash = digest(handle)
                if not default_storage.exists(name):
                    with path.open('rb') as handle:
                        saved = default_storage.save(name, File(handle))
                    uploaded.append(saved)
                    if saved != name:
                        raise CommandError('A media key collision occurred; import stopped.')
                with default_storage.open(name, 'rb') as handle:
                    if digest(handle) != local_hash:
                        raise CommandError('An uploaded file does not match its local source.')
            with transaction.atomic():
                # Prevent a second import or an active app from writing into this first transfer.
                with connection.cursor() as cursor:
                    tables = [m._meta.db_table for m in apps.get_app_config('studio').get_models()]
                    tables += ['auth_user', 'auth_group']
                    cursor.execute('LOCK TABLE ' + ', '.join(connection.ops.quote_name(t) for t in tables) + ' IN ACCESS EXCLUSIVE MODE')
                assert_empty()
                StageDefinition.objects.all().delete()  # Only the untouched migration defaults.
                call_command('loaddata', str(fixture), verbosity=0, stdout=io.StringIO())
                for label, count in counts.items():
                    if apps.get_model(label).objects.count() != count:
                        raise CommandError('Imported record counts do not match the source.')
                # User hashes must survive exactly; import must not reset anyone's password.
                for row in records:
                    if row['model'] == 'auth.user':
                        if get_user_model().objects.get(pk=row['pk']).password != row['fields']['password']:
                            raise CommandError('Login verification failed.')
        except Exception:
            for name in uploaded:
                default_storage.delete(name)
            raise
        self.stdout.write(self.style.SUCCESS('Workspace imported and verified. Existing usernames and password hashes retained.'))
