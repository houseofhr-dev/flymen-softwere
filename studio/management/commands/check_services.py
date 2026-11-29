import secrets
from uuid import uuid4
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = 'Check the configured database and write/read/delete one temporary storage object.'

    def handle(self, *args, **options):
        name = None
        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1')
                assert cursor.fetchone()[0] == 1
            self.stdout.write('Database connection OK (' + connection.vendor + ').')
            payload = secrets.token_bytes(64)
            name = default_storage.save('_health/' + uuid4().hex, ContentFile(payload))
            with default_storage.open(name, 'rb') as handle:
                if handle.read() != payload:
                    raise CommandError('Storage read-back did not match the uploaded bytes.')
            default_storage.delete(name)
            if default_storage.exists(name):
                raise CommandError('Storage deletion did not complete.')
            name = None
            self.stdout.write(self.style.SUCCESS('Storage write/read/delete OK (' + settings.MEDIA_BACKEND + ').'))
        except CommandError:
            raise
        except Exception as error:
            # Third-party exceptions can contain a signed URL or connection string.
            raise CommandError('Service check failed: ' + type(error).__name__ + '. Check the private environment settings.') from None
        finally:
            if name:
                default_storage.delete(name)
