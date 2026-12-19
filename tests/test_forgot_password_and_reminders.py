from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import User, UserRole
from apps.tenants.models import School, SchoolStatus


class ForgotPasswordTests(TestCase):
    def setUp(self):
        cache.clear()
        self.school = School.objects.create(name='FP School', code='FPS', subdomain='fps', status=SchoolStatus.ACTIVE)
        self.user = User.objects.create_user(
            username='fp_parent', email='parent@example.com', password='Old-pass-123',
            school=self.school, role=UserRole.PARENT,
        )

    def test_page_renders_and_login_links_to_it(self):
        self.assertEqual(self.client.get(reverse('forgot_password')).status_code, 200)
        self.assertContains(self.client.get(reverse('login')), reverse('forgot_password'))

    def test_known_email_receives_single_use_setup_link(self):
        resp = self.client.post(reverse('forgot_password'), {'identifier': 'PARENT@example.com'})
        self.assertRedirects(resp, reverse('login'), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['parent@example.com'])
        self.assertIn('/accounts/setup-password/', mail.outbox[0].body)

    def test_username_works_too(self):
        self.client.post(reverse('forgot_password'), {'identifier': 'fp_parent'})
        self.assertEqual(len(mail.outbox), 1)

    def test_unknown_account_gets_same_response_and_no_email(self):
        known = self.client.post(reverse('forgot_password'), {'identifier': 'parent@example.com'})
        unknown = self.client.post(reverse('forgot_password'), {'identifier': 'nobody@example.com'})
        self.assertEqual(known.status_code, unknown.status_code)
        self.assertEqual(known['Location'], unknown['Location'])
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'fp-rate'}})
    def test_rate_limited(self):
        from django.core.cache import caches
        caches['default'].clear()
        for _ in range(11):
            self.client.post(reverse('forgot_password'), {'identifier': 'parent@example.com'})
        self.assertEqual(len(mail.outbox), 10)


class DailyPaymentReminderTaskTests(TestCase):
    def test_runs_for_each_active_school_and_isolates_failures(self):
        from apps.communication.tasks import run_daily_payment_reminders

        ok = School.objects.create(name='OK', code='OK1', subdomain='ok1', status=SchoolStatus.ACTIVE)
        bad = School.objects.create(name='Bad', code='BAD', subdomain='bad', status=SchoolStatus.ACTIVE)
        School.objects.create(name='Pending', code='PEN', subdomain='pen')  # not ACTIVE: skipped

        def fake_run(school, target_date=None):
            if school.pk == bad.pk:
                raise RuntimeError('boom')
            return {'reminders_dispatched': 3}

        with patch('apps.communication.services.PaymentReminderService.run_due_date_reminders', side_effect=fake_run) as run:
            totals = run_daily_payment_reminders()

        self.assertEqual(run.call_count, 2)
        self.assertEqual(totals, {'schools': 1, 'reminders_dispatched': 3, 'failed_schools': 1})
        self.assertIn(ok.pk, [c.args[0].pk for c in run.call_args_list])
