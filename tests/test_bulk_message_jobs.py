"""Bulk parent messaging runs as a background job; pages poll for the result."""
import json
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User, UserRole
from apps.communication import bulk_jobs
from apps.communication.models import BulkMessageJob
from tests import test_report_card_sms as rc


class BulkMessageJobTests(TestCase):
    setUp = rc.ReportCardSMSTests.setUp

    def send(self):
        self.client.force_login(self.admin)
        payload = {'section_id': self.section10a.id, 'period_id': self.period.id,
                   'student_ids': [str(self.student1.id)], 'lang': 'pref'}
        return self.client.post(reverse('assessments:report_cards_sms_send'), data=json.dumps(payload),
                                content_type='application/json')

    @patch('apps.communication.tasks.run_bulk_message_job.apply_async')
    def test_queued_job_is_polled_until_done(self, apply_async):
        resp = self.send()
        self.assertEqual(resp.status_code, 202)
        data = resp.json()
        self.assertTrue(data['queued'])
        job = BulkMessageJob.objects.get(pk=data['job_id'])
        apply_async.assert_called_once_with(args=[str(job.pk)], retry=False)
        self.assertEqual(job.status, BulkMessageJob.STATUS_QUEUED)

        self.assertEqual(self.client.get(data['status_url']).status_code, 202)

        bulk_jobs.execute(job.pk)          # what the Celery worker does
        bulk_jobs.execute(job.pk)          # a duplicate delivery is a no-op
        done = self.client.get(data['status_url'])
        self.assertEqual(done.status_code, 200)
        self.assertEqual(done.json()['dispatched'], 1)
        self.assertEqual(done.json()['total_students'], 1)

    @patch('apps.communication.tasks.run_bulk_message_job.apply_async')
    def test_status_hidden_from_other_users(self, _):
        data = self.send().json()
        other = User.objects.create_user(username='other_staff', password='x', school=self.school,
                                         role=UserRole.TEACHER, must_change_password=False)
        self.client.force_login(other)
        self.assertEqual(self.client.get(data['status_url']).status_code, 404)

    @patch('apps.communication.tasks.run_bulk_message_job.apply_async', side_effect=ConnectionError('no broker'))
    def test_runs_inline_when_broker_down(self, _):
        resp = self.send()
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['dispatched'], 1)
        self.assertEqual(BulkMessageJob.objects.get().status, BulkMessageJob.STATUS_DONE)

    @patch('apps.communication.bulk_jobs._run', side_effect=RuntimeError('provider exploded'))
    def test_failed_job_reports_error(self, _):
        resp = self.send()
        self.assertEqual(resp.status_code, 500)
        self.assertIn('provider exploded', resp.json()['error'])
        self.assertEqual(BulkMessageJob.objects.get().status, BulkMessageJob.STATUS_FAILED)
