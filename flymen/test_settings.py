"""Tests are always isolated from the configured cloud workspace."""
import os

os.environ['FLYMEN_ENV_FILE'] = ''
os.environ.pop('DATABASE_URL', None)
os.environ.pop('RENDER', None)
os.environ['MEDIA_BACKEND'] = 'local'
os.environ['DJANGO_DEBUG'] = '1'
from .settings import *  # noqa: E402,F403

DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}
