"""
Health endpoints for load balancers and uptime monitors.

  /health/          liveness: the app can reach the database.
  /ready/           readiness: database AND cache really work (the cache backs
                    login rate limits and throttling). 503 if either fails.
  /health/workers/  background jobs: a Celery worker has run the heartbeat task
                    recently (beat schedules it every minute). 503 when stale,
                    which means backups, reminders and bulk SMS are not running.

Responses never include exception text; failures are logged instead.
"""
import logging
import time
import uuid

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache

logger = logging.getLogger('health')

HEARTBEAT_CACHE_KEY = 'health:celery_heartbeat'


def check_database():
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
        return True
    except Exception:
        logger.exception('Health check: database unreachable')
        return False


def check_cache():
    """Write then read a unique value: proves the cache server is reachable and storing."""
    key = f'health:probe:{uuid.uuid4().hex}'
    try:
        cache.set(key, '1', timeout=10)
        ok = cache.get(key) == '1'
        cache.delete(key)
    except Exception:
        logger.exception('Health check: cache unreachable')
        return False
    if not ok:
        logger.error('Health check: cache did not return a value it just stored')
    return ok


def record_celery_heartbeat():
    cache.set(HEARTBEAT_CACHE_KEY, time.time(), timeout=None)


def celery_heartbeat_age():
    """Seconds since a worker last ran the heartbeat task, or None if never/unknown."""
    try:
        beat = cache.get(HEARTBEAT_CACHE_KEY)
    except Exception:
        logger.exception('Health check: cache unreachable while reading Celery heartbeat')
        return None
    return None if beat is None else max(0.0, time.time() - float(beat))


@never_cache
def health_check_view(request):
    if not check_database():
        return JsonResponse({'status': 'unhealthy', 'database': 'error'}, status=503)
    return JsonResponse({'status': 'healthy', 'database': 'healthy', 'service': 'Ethiopian School SaaS'})


@never_cache
def readiness_check_view(request):
    db_ok, cache_ok = check_database(), check_cache()
    body = {
        'status': 'ready' if db_ok and cache_ok else 'not_ready',
        'database': 'connected' if db_ok else 'error',
        'cache': 'operational' if cache_ok else 'error',
    }
    return JsonResponse(body, status=200 if db_ok and cache_ok else 503)


@never_cache
def workers_check_view(request):
    max_age = getattr(settings, 'CELERY_HEARTBEAT_MAX_AGE', 300)
    age = celery_heartbeat_age()
    if age is None:
        return JsonResponse({'status': 'down', 'celery': 'no heartbeat recorded'}, status=503)
    ok = age <= max_age
    return JsonResponse({'status': 'ok' if ok else 'stale', 'last_heartbeat_seconds_ago': round(age)},
                        status=200 if ok else 503)
