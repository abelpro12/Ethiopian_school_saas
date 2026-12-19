"""
Testing settings for EthioSchool SaaS.
Inherits from development settings and overrides anything that would
interfere with the Django test runner.
"""
from .development import *  # noqa

# ─── Disable django-axes during tests ────────────────────────────────────────
# The AxesBackend requires a `request` object via authenticate(request=...).
# Django's TestClient.login() uses the default authenticate() path without
# a request, which causes AxesBackendRequestParameterRequired to be raised.
# Disabling axes during testing lets us keep the login brute-force protection
# in production without breaking the test suite.
AXES_ENABLED = False

# AxesStandaloneBackend handles authentication gracefully even when AXES_ENABLED = False
# while preventing the (axes.W003) configuration warning.
AUTHENTICATION_BACKENDS = [
    'axes.backends.AxesStandaloneBackend',
    'django.contrib.auth.backends.ModelBackend',
]

# ─── Speed up password hashing in tests ──────────────────────────────────────
PASSWORD_HASHERS = [
    'django.contrib.auth.hashers.MD5PasswordHasher',
]

import os

# ─── Database Configuration: DATABASE_URL or in-memory SQLite ─────────────────
# When DATABASE_URL is provided (e.g. CI PostgreSQL 15 service container),
# parse it via dj-database-url; otherwise fall back to in-memory SQLite for fast local testing.
_database_url = os.environ.get('DATABASE_URL', '').strip()
if _database_url:
    import dj_database_url
    DATABASES = {
        'default': dj_database_url.parse(
            _database_url,
            conn_max_age=600,
            conn_health_checks=True,
        )
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': ':memory:',
        }
    }

# ─── Disable caching ─────────────────────────────────────────────────────────
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.dummy.DummyCache',
    }
}

# ─── Use console email backend ────────────────────────────────────────────────
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'

# ─── Disable Celery / background tasks ───────────────────────────────────────
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True

# ─── Webhook secret must be set even in tests to avoid ImproperlyConfigured ──
# The secure webhook verify_webhook_signature now raises ImproperlyConfigured
# if CHAPA_WEBHOOK_SECRET is missing. Provide a dummy value for test isolation.
CHAPA_WEBHOOK_SECRET = 'test-webhook-secret-do-not-use-in-production'

# ─── Mock SMS in tests to prevent live gateway HTTP calls ────────────────────
TESTING = True
HAHU_API_SECRET = None
HAHU_DEVICE_ID = None
SMSETHIOPIA_API_KEY = None
AFROMESSAGE_API_KEY = None
SMS_API_KEY = None

# Existing tests log staff in directly; 2FA tests enable enforcement explicitly.
TWO_FACTOR_ENFORCED = False
