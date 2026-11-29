import os
import secrets
from pathlib import Path
from dotenv import load_dotenv
import dj_database_url
from botocore.config import Config

BASE_DIR = Path(__file__).resolve().parent.parent
env_file = os.environ.get('FLYMEN_ENV_FILE', str(BASE_DIR / '.env'))
if env_file:
    load_dotenv(env_file, override=False)
DEBUG = os.environ.get('DJANGO_DEBUG', '1') == '1'
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', '')
if not SECRET_KEY:
    if not DEBUG:
        raise RuntimeError('Set DJANGO_SECRET_KEY before running in production.')
    secret_path = BASE_DIR / '.local-secret'
    try:
        with secret_path.open('x') as handle:
            secret_path.chmod(0o600)
            handle.write(secrets.token_urlsafe(64))
    except FileExistsError:
        pass
    SECRET_KEY = secret_path.read_text().strip()

ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1,[::1]').split(',')
CSRF_TRUSTED_ORIGINS = list(filter(None, os.environ.get('DJANGO_CSRF_TRUSTED_ORIGINS', '').split(',')))
render_hostname = os.environ.get('RENDER_EXTERNAL_HOSTNAME', '').strip()
if render_hostname:
    ALLOWED_HOSTS.append(render_hostname)
    CSRF_TRUSTED_ORIGINS.append('https://' + render_hostname)
ALLOW_SETUP = os.environ.get('FLYMEN_ALLOW_SETUP', '1' if DEBUG else '0') == '1'
INSTALLED_APPS = [
    'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions',
    'django.contrib.messages', 'django.contrib.staticfiles', 'studio',
]
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware', 'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware', 'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware', 'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware', 'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
ROOT_URLCONF = 'flymen.urls'
TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates', 'DIRS': [], 'APP_DIRS': True,
    'OPTIONS': {'context_processors': [
        'django.template.context_processors.request', 'django.contrib.auth.context_processors.auth',
        'django.contrib.messages.context_processors.messages',
        'studio.preferences.display_context',
    ]},
}]
WSGI_APPLICATION = 'flymen.wsgi.application'
ASGI_APPLICATION = 'flymen.asgi.application'
database_url = os.environ.get('DATABASE_URL', '').strip()
if database_url:
    DATABASES = {'default': dj_database_url.parse(database_url, conn_max_age=60, conn_health_checks=True)}
    if DATABASES['default']['ENGINE'] != 'django.db.backends.postgresql':
        raise RuntimeError('DATABASE_URL must be a PostgreSQL URL.')
    DATABASES['default']['DISABLE_SERVER_SIDE_CURSORS'] = True  # Neon pooled connection
    DATABASES['default']['OPTIONS'].setdefault('sslmode', 'require')
    DATABASES['default']['OPTIONS']['connect_timeout'] = 15
else:
    DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3',
        'NAME': os.environ.get('FLYMEN_DATABASE', str(BASE_DIR / 'db.sqlite3')),
        'OPTIONS': {'timeout': 20, 'transaction_mode': 'IMMEDIATE'}}}
if os.environ.get('RENDER') == 'true' and not database_url:
    raise RuntimeError('Set DATABASE_URL on Render; its local filesystem is temporary.')
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]
LANGUAGE_CODE = 'en-in'
TIME_ZONE = 'Asia/Kolkata'
USE_I18N = True
USE_TZ = True
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'},
}
MEDIA_BACKEND = os.environ.get('MEDIA_BACKEND', 'local')
if MEDIA_BACKEND == 's3':
    storage_vars = ('AWS_ENDPOINT_URL_S3', 'AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_STORAGE_BUCKET_NAME', 'AWS_REGION')
    missing = [key for key in storage_vars if not os.environ.get(key)]
    if missing:
        raise RuntimeError('Missing storage settings: ' + ', '.join(missing))
    endpoint = os.environ['AWS_ENDPOINT_URL_S3'].replace('\\:', ':').rstrip('/')
    if not endpoint.startswith('https://'):
        raise RuntimeError('AWS_ENDPOINT_URL_S3 must use HTTPS.')
    STORAGES['default'] = {
        'BACKEND': 'storages.backends.s3.S3Storage',
        'OPTIONS': {
            'endpoint_url': endpoint,
            'access_key': os.environ['AWS_ACCESS_KEY_ID'],
            'secret_key': os.environ['AWS_SECRET_ACCESS_KEY'],
            'bucket_name': os.environ['AWS_STORAGE_BUCKET_NAME'],
            'region_name': os.environ['AWS_REGION'],
            'default_acl': None,
            'querystring_auth': True,
            'querystring_expire': 300,
            'file_overwrite': False,
            'max_memory_size': 2 * 1024 * 1024,
            'object_parameters': {'CacheControl': 'private, no-store'},
            'client_config': Config(signature_version='s3v4', s3={'addressing_style': 'path'},
                connect_timeout=10, read_timeout=30, retries={'max_attempts': 3},
                request_checksum_calculation='when_required', response_checksum_validation='when_required'),
        },
    }
elif MEDIA_BACKEND != 'local':
    raise RuntimeError('MEDIA_BACKEND must be local or s3.')
if os.environ.get('RENDER') == 'true' and MEDIA_BACKEND != 's3':
    raise RuntimeError('Set MEDIA_BACKEND=s3 on Render to preserve uploads.')
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
LOGIN_URL = '/login/'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/login/'
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
    SECURE_REDIRECT_EXEMPT = [r'^healthz/$']
    SECURE_HSTS_SECONDS = 3600

# Private files are served only through authenticated order routes.
MEDIA_ROOT = Path(os.environ.get('FLYMEN_MEDIA_ROOT', str(BASE_DIR / 'private_uploads')))
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 30 * 1024 * 1024
