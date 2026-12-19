import os
from .base import *

# ─── CORE SECURITY ───────────────────────────────────────────────────────────
DEBUG = False

# REQUIRED: must be set in environment — comma-separated list of allowed domains
_raw_hosts = os.environ.get('ALLOWED_HOSTS', '')
ALLOWED_HOSTS = [h.strip() for h in _raw_hosts.split(',') if h.strip()]
if not ALLOWED_HOSTS:
    raise RuntimeError(
        'CRITICAL: ALLOWED_HOSTS environment variable is not configured. '
        'Set ALLOWED_HOSTS to a comma-separated list of production domain names (e.g. school.et,*.school.et).'
    )

# ─── CSRF TRUSTED ORIGINS ────────────────────────────────────────────────────
# Enforce restrictive HTTPS origins in production instead of local development defaults
_raw_origins = os.environ.get('CSRF_TRUSTED_ORIGINS', '')
if _raw_origins:
    CSRF_TRUSTED_ORIGINS = [o.strip() for o in _raw_origins.split(',') if o.strip()]
else:
    CSRF_TRUSTED_ORIGINS = [
        f"https://{h}" if not h.startswith('https://') and not h.startswith('http://') else h
        for h in ALLOWED_HOSTS
        if h and h not in ('*', 'localhost', '127.0.0.1')
    ]

SECRET_KEY = os.environ.get('SECRET_KEY')
if not SECRET_KEY:
    raise RuntimeError(
        'CRITICAL: SECRET_KEY environment variable is not set. '
        'Generate one with: python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"'
    )

# Enforce secure file permissions on .env in POSIX production environments
_env_path = BASE_DIR / '.env'
if _env_path.exists() and os.name == 'posix':
    import stat
    import warnings
    _mode = _env_path.stat().st_mode
    if _mode & 0o077:
        warnings.warn(
            f"HOST SECURITY ALERT: Production environment file ({_env_path}) has insecure permissions "
            f"({oct(_mode)[-4:]}). Restrict permissions immediately to chmod 0600 (owner read/write only).",
            RuntimeWarning
        )

# ─── HTTPS / TLS & PROXY SECURITY ───────────────────────────────────────────
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = True
# Load-balancer / uptime probes often use plain HTTP inside the network; don't redirect them.
SECURE_REDIRECT_EXEMPT = [r'^health/', r'^ready/$']
SECURE_HSTS_SECONDS = 31536000          # 1 year
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True

# Explicit list of trusted reverse proxy IP addresses or CIDR blocks.
# Only requests whose socket REMOTE_ADDR matches these addresses will have their
# X-Real-IP / X-Forwarded-For headers inspected.
# Defaults to loopback ('127.0.0.1', '::1') for single-host reverse-proxy setups.
# For multi-tier or containerized topologies (e.g. Nginx on Docker bridge network),
# configure SECURE_PROXY_IPS in the environment with verified proxy IPs or CIDR blocks.
# Untrusted connections fail closed: forwarded headers are discarded.
_raw_secure_proxy_ips = os.environ.get('SECURE_PROXY_IPS', '127.0.0.1,::1')
SECURE_PROXY_IPS = {ip.strip() for ip in _raw_secure_proxy_ips.split(',') if ip.strip()}

# ─── COOKIE SECURITY ─────────────────────────────────────────────────────────
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'

# ─── ADDITIONAL SECURITY HEADERS ─────────────────────────────────────────────
X_FRAME_OPTIONS = 'DENY'
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_BROWSER_XSS_FILTER = True
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'

# ─── REST FRAMEWORK PRODUCTION SECURITY ──────────────────────────────────────
# Explicitly enforce JWT & Session auth ONLY — BasicAuthentication is strictly disabled
REST_FRAMEWORK['DEFAULT_AUTHENTICATION_CLASSES'] = [
    'apps.api.authentication.TwoFactorJWTAuthentication',
    'rest_framework.authentication.SessionAuthentication',
]

# ─── DATABASE: PostgreSQL via DATABASE_URL env var ───────────────────────────
VALID_SSL_MODES = {'require', 'verify-ca', 'verify-full'}
_raw_sslmode = os.environ.get('DB_SSLMODE', 'require').strip().lower()
if _raw_sslmode not in VALID_SSL_MODES:
    raise RuntimeError(
        f"CRITICAL SECURITY CONFIGURATION: DB_SSLMODE='{_raw_sslmode}' is not permitted in production. "
        f"Production PostgreSQL requires one of: {', '.join(sorted(VALID_SSL_MODES))}."
    )
DB_SSLMODE = _raw_sslmode
DB_SSLROOTCERT = os.environ.get('DB_SSLROOTCERT', '').strip() or None

_database_url = os.environ.get('DATABASE_URL', '')
if _database_url:
    try:
        import dj_database_url
        db_config = dj_database_url.parse(
            _database_url,
            conn_max_age=600,
            conn_health_checks=True,
            ssl_require=True,
        )
        db_config.setdefault('OPTIONS', {})
        db_config['OPTIONS']['sslmode'] = DB_SSLMODE
        if DB_SSLROOTCERT:
            db_config['OPTIONS']['sslrootcert'] = DB_SSLROOTCERT
        DATABASES = {'default': db_config}
    except ImportError:
        raise RuntimeError(
            'DATABASE_URL is set but dj-database-url is not installed. '
            'Add dj-database-url to requirements/production.txt'
        )
else:
    options = {'sslmode': DB_SSLMODE}
    if DB_SSLROOTCERT:
        options['sslrootcert'] = DB_SSLROOTCERT
    # Fallback: manual PostgreSQL config via individual env vars
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.environ.get('DB_NAME', 'ethioschool_prod'),
            'USER': os.environ.get('DB_USER', 'ethioschool'),
            'PASSWORD': os.environ.get('DB_PASSWORD', ''),
            'HOST': os.environ.get('DB_HOST', 'localhost'),
            'PORT': os.environ.get('DB_PORT', '5432'),
            'CONN_MAX_AGE': 600,
            'OPTIONS': options,
        }
    }

# ─── CACHE: Redis ────────────────────────────────────────────────────────────
REDIS_URL = os.environ.get('REDIS_URL', 'redis://localhost:6379/1')
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.redis.RedisCache',
        'LOCATION': REDIS_URL,
        # Django's built-in Redis backend: no django-redis CLIENT_CLASS option here
        # (passing one raises TypeError on every cache call).
        'KEY_PREFIX': 'ethioschool',
        'TIMEOUT': 300,
    }
}

# ─── SESSIONS: Use Redis-backed sessions ─────────────────────────────────────
# cached_db provides Redis-speed reads while safely persisting sessions to PostgreSQL,
# ensuring user sessions survive Redis restarts or cache evictions.
SESSION_ENGINE = 'django.contrib.sessions.backends.cached_db'
SESSION_CACHE_ALIAS = 'default'

# ─── CELERY ──────────────────────────────────────────────────────────────────
CELERY_BROKER_URL = os.environ.get('CELERY_BROKER_URL', REDIS_URL)
CELERY_RESULT_BACKEND = os.environ.get('REDIS_URL', REDIS_URL)

# ─── EMAIL ───────────────────────────────────────────────────────────────────
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = os.environ.get('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', 587))
EMAIL_USE_TLS = True
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'EthioSchool SaaS <noreply@ethioschool.et>')

# ─── LOGGING ─────────────────────────────────────────────────────────────────
LOGS_DIR = BASE_DIR / 'logs'
LOGS_DIR.mkdir(parents=True, exist_ok=True)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {module} {process:d} {thread:d} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'file': {
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': LOGS_DIR / 'django.log',
            'maxBytes': 10 * 1024 * 1024,  # 10 MB
            'backupCount': 5,
            'formatter': 'verbose',
        },
        'security_file': {
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': LOGS_DIR / 'security.log',
            'maxBytes': 5 * 1024 * 1024,
            'backupCount': 3,
            'formatter': 'verbose',
        },
    },
    'loggers': {
        'django': {
            'handlers': ['file'],
            'level': 'WARNING',
        },
        'django.security': {
            'handlers': ['security_file'],
            'level': 'INFO',
            'propagate': False,
        },
        'axes': {
            'handlers': ['security_file'],
            'level': 'WARNING',
            'propagate': False,
        },
    },
}

# ─── DJANGO-AXES (login rate limiting) ───────────────────────────────────────
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = 1           # Lock for 1 hour after 5 failures
AXES_LOCKOUT_URL = '/login/?locked=1'
AXES_RESET_ON_SUCCESS = True
AXES_ENABLE_ADMIN = True
AXES_CACHE = 'default'

# ─── CHAPA (production keys MUST be real live keys) ──────────────────────────
CHAPA_SECRET_KEY = os.environ.get('CHAPA_SECRET_KEY', '')
CHAPA_PUBLIC_KEY = os.environ.get('CHAPA_PUBLIC_KEY', '')
CHAPA_WEBHOOK_SECRET = os.environ.get('CHAPA_WEBHOOK_SECRET', '')
if not CHAPA_SECRET_KEY:
    import warnings
    warnings.warn('CHAPA_SECRET_KEY not set — payment processing will fail.', RuntimeWarning)


# ─── STATIC & MEDIA STORAGE (Whitenoise + AWS S3) ────────────────────────────
AWS_ACCESS_KEY_ID = os.environ.get('AWS_ACCESS_KEY_ID')
AWS_SECRET_ACCESS_KEY = os.environ.get('AWS_SECRET_ACCESS_KEY')
AWS_STORAGE_BUCKET_NAME = os.environ.get('AWS_STORAGE_BUCKET_NAME')
AWS_S3_REGION_NAME = os.environ.get('AWS_S3_REGION_NAME', 'us-east-1')
AWS_S3_SIGNATURE_VERSION = 's3v4'
AWS_S3_FILE_OVERWRITE = False
AWS_DEFAULT_ACL = None
AWS_S3_VERIFY = True

STORAGES = {
    "default": {
        "BACKEND": "storages.backends.s3.S3Storage" if AWS_STORAGE_BUCKET_NAME else "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

# ─── DATABASE BACKUPS (django-dbbackup to S3) ──────────────────────────────
DBBACKUP_STORAGE = 'storages.backends.s3.S3Storage'
DBBACKUP_STORAGE_OPTIONS = {
    'access_key': AWS_ACCESS_KEY_ID,
    'secret_key': AWS_SECRET_ACCESS_KEY,
    'bucket_name': AWS_STORAGE_BUCKET_NAME,
    'region_name': AWS_S3_REGION_NAME,
    'default_acl': 'private',
    'location': 'database_backups/'
}
