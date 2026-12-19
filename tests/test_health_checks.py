"""Liveness, readiness and Celery-worker health endpoints."""
import time
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.platform_management.tasks import celery_heartbeat
from core import health

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'health-tests'}}


@override_settings(CACHES=LOCMEM)
class HealthCheckTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_liveness_ok(self):
        resp = self.client.get('/health/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['database'], 'healthy')
        self.assertIn('no-cache', resp['Cache-Control'])

    def test_liveness_database_down_hides_error_text(self):
        with mock.patch('core.health.connection.cursor', side_effect=Exception('password authentication failed for user x')):
            with self.assertLogs('health', 'ERROR'):
                resp = self.client.get('/health/')
        self.assertEqual(resp.status_code, 503)
        self.assertNotIn('password', resp.content.decode())

    def test_ready_when_db_and_cache_work(self):
        resp = self.client.get('/ready/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {'status': 'ready', 'database': 'connected', 'cache': 'operational'})

    def test_not_ready_when_cache_errors(self):
        with mock.patch('core.health.cache.set', side_effect=ConnectionError('redis down')):
            with self.assertLogs('health', 'ERROR'):
                resp = self.client.get('/ready/')
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(resp.json()['cache'], 'error')

    @override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.dummy.DummyCache'}})
    def test_not_ready_when_cache_silently_drops_values(self):
        # A cache that "works" but stores nothing used to be reported as operational.
        with self.assertLogs('health', 'ERROR'):
            resp = self.client.get('/ready/')
        self.assertEqual(resp.status_code, 503)

    def test_workers_down_without_heartbeat(self):
        resp = self.client.get('/health/workers/')
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(resp.json()['status'], 'down')

    def test_workers_ok_after_heartbeat_task_runs(self):
        celery_heartbeat.apply()
        resp = self.client.get('/health/workers/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['status'], 'ok')

    @override_settings(CELERY_HEARTBEAT_MAX_AGE=300)
    def test_workers_stale_heartbeat(self):
        cache.set(health.HEARTBEAT_CACHE_KEY, time.time() - 600, timeout=None)
        resp = self.client.get('/health/workers/')
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(resp.json()['status'], 'stale')
        self.assertGreaterEqual(resp.json()['last_heartbeat_seconds_ago'], 600)

    def test_heartbeat_is_on_the_beat_schedule(self):
        from django.conf import settings
        entry = settings.CELERY_BEAT_SCHEDULE['celery_heartbeat']
        self.assertEqual(entry['task'], 'apps.platform_management.tasks.celery_heartbeat')
        self.assertLessEqual(entry['schedule'], 60)
