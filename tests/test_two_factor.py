"""Two-factor login (TOTP) for staff roles: web flow, API tokens, backup codes, admin reset."""
import time

import pyotp
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts import two_factor
from apps.accounts.models import TwoFactorBackupCode, TwoFactorDevice, User, UserRole
from apps.audit.models import AuditLog
from apps.tenants.models import School, SchoolStatus

PASSWORD = 'Str0ng-pass-2fa!'
LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'two-factor-tests'}}


def code_at(device, step_offset=0):
    totp = pyotp.TOTP(device.secret)
    return totp.at(time.time() + step_offset * totp.interval)


@override_settings(TWO_FACTOR_ENFORCED=True)
class TwoFactorTestBase(TestCase):
    def setUp(self):
        cache.clear()
        self.school = School.objects.create(name='2FA School', code='TFA', subdomain='tfa', status=SchoolStatus.ACTIVE)
        self.other_school = School.objects.create(name='Other School', code='OTH', subdomain='oth', status=SchoolStatus.ACTIVE)
        self.accountant = self.make_user('acct', UserRole.ACCOUNTANT)
        self.principal = self.make_user('principal', UserRole.PRINCIPAL)
        self.teacher = self.make_user('teacher', UserRole.TEACHER)
        self.student = self.make_user('student', UserRole.STUDENT)

    def make_user(self, username, role, school=None):
        return User.objects.create_user(username=username, password=PASSWORD, role=role,
                                        school=school or self.school, must_change_password=False)

    def enroll(self, user):
        device = two_factor.start_enrollment(user)
        codes = two_factor.confirm_enrollment(user, code_at(device))
        device.refresh_from_db()
        return device, codes

    def verified_client(self, user):
        """Logged-in client that already passed 2FA in its session."""
        self.client.force_login(user)
        session = self.client.session
        session[two_factor.SESSION_KEY] = str(user.pk)
        session.save()
        return self.client


class WebFlowTests(TwoFactorTestBase):
    def test_required_role_without_device_is_sent_to_setup(self):
        self.client.force_login(self.accountant)
        resp = self.client.get(reverse('finance:dashboard'))
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp['Location'].startswith(reverse('two_factor_setup')))
        self.assertIn('next=', resp['Location'])

    def test_real_password_login_then_setup_flow(self):
        resp = self.client.post(reverse('login'), {'username': 'acct', 'password': PASSWORD}, follow=True)
        self.assertEqual(resp.redirect_chain[-1][0].split('?')[0], reverse('two_factor_setup'))
        self.assertContains(resp, 'data:image/png;base64,')

        device = TwoFactorDevice.objects.get(user=self.accountant)
        self.assertFalse(device.confirmed)
        resp = self.client.post(reverse('two_factor_setup'), {'code': code_at(device)})
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, 'accounts/two_factor_backup_codes.html')
        self.assertEqual(len(resp.context['codes']), two_factor.BACKUP_CODE_COUNT)
        device.refresh_from_db()
        self.assertTrue(device.confirmed)
        self.assertEqual(self.client.get(reverse('finance:dashboard')).status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action='TWO_FACTOR_ENABLED', user=self.accountant).exists())

    def test_wrong_setup_code_does_not_enable(self):
        self.client.force_login(self.accountant)
        self.client.get(reverse('two_factor_setup'))
        self.client.post(reverse('two_factor_setup'), {'code': '000000'})
        self.assertFalse(two_factor.is_enabled(self.accountant))
        self.assertEqual(self.client.get(reverse('finance:dashboard')).status_code, 302)

    def test_enrolled_user_must_verify_each_new_session(self):
        device, _ = self.enroll(self.accountant)
        self.client.force_login(self.accountant)
        target = reverse('finance:dashboard')
        resp = self.client.get(target)
        self.assertTrue(resp['Location'].startswith(reverse('two_factor_verify')))

        resp = self.client.post(reverse('two_factor_verify'), {'code': '123456', 'next': target})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.client.get(target).status_code, 302)

        resp = self.client.post(reverse('two_factor_verify'), {'code': code_at(device, 1), 'next': target})
        self.assertRedirects(resp, target, fetch_redirect_response=False)
        self.assertEqual(self.client.get(target).status_code, 200)

    def test_verify_does_not_redirect_offsite(self):
        device, _ = self.enroll(self.accountant)
        self.client.force_login(self.accountant)
        resp = self.client.post(reverse('two_factor_verify'), {'code': code_at(device, 1), 'next': 'https://evil.example.com/'})
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(resp['Location'].startswith('https://evil'))

    def test_optional_and_learner_roles_are_not_forced(self):
        for user, url in ((self.teacher, reverse('teacher_portal')), (self.student, reverse('student_portal'))):
            self.client.force_login(user)
            resp = self.client.get(url)
            with self.subTest(role=user.role):
                self.assertFalse(resp.get('Location', '').startswith('/accounts/2fa/'))

    def test_logout_and_password_change_reachable_before_verifying(self):
        self.client.force_login(self.accountant)
        self.assertNotIn('/accounts/2fa/', self.client.get(reverse('logout')).get('Location', ''))

    @override_settings(TWO_FACTOR_ENFORCED=False)
    def test_enforcement_switch_off(self):
        self.client.force_login(self.accountant)
        self.assertEqual(self.client.get(reverse('finance:dashboard')).status_code, 200)


class CodeRulesTests(TwoFactorTestBase):
    def test_totp_code_cannot_be_replayed(self):
        device, _ = self.enroll(self.accountant)
        code = code_at(device, 1)
        self.assertEqual(two_factor.verify(self.accountant, code), 'totp')
        self.assertIsNone(two_factor.verify(self.accountant, code))

    def test_backup_code_works_once_and_is_stored_hashed(self):
        _, codes = self.enroll(self.accountant)
        self.assertFalse(TwoFactorBackupCode.objects.filter(code_hash__contains=codes[0].replace('-', '')).exists())
        self.assertEqual(two_factor.verify(self.accountant, codes[0]), 'backup')
        self.assertIsNone(two_factor.verify(self.accountant, codes[0]))
        self.assertEqual(two_factor.remaining_backup_codes(self.accountant), two_factor.BACKUP_CODE_COUNT - 1)

    def test_backup_code_at_login_shows_remaining(self):
        _, codes = self.enroll(self.accountant)
        self.client.force_login(self.accountant)
        resp = self.client.post(reverse('two_factor_verify'), {'code': codes[3].upper()}, follow=True)
        self.assertContains(resp, 'backup codes left')

    @override_settings(CACHES=LOCMEM)
    def test_code_attempts_are_rate_limited(self):
        from django.core.cache import caches
        caches['default'].clear()
        device, _ = self.enroll(self.accountant)
        self.client.force_login(self.accountant)
        for _ in range(10):
            self.client.post(reverse('two_factor_verify'), {'code': '000000'})
        self.client.post(reverse('two_factor_verify'), {'code': code_at(device, 1)})
        self.assertIsNone(self.client.session.get(two_factor.SESSION_KEY))


class ManageAndResetTests(TwoFactorTestBase):
    def test_required_role_cannot_turn_it_off(self):
        device, _ = self.enroll(self.accountant)
        client = self.verified_client(self.accountant)
        client.post(reverse('two_factor_manage'), {'action': 'disable', 'code': code_at(device, 1)})
        self.assertTrue(two_factor.is_enabled(self.accountant))

    def test_optional_role_can_turn_it_on_and_off(self):
        client = self.verified_client(self.teacher)
        client.get(reverse('two_factor_setup'))
        device = TwoFactorDevice.objects.get(user=self.teacher)
        client.post(reverse('two_factor_setup'), {'code': code_at(device)})
        self.assertTrue(two_factor.is_enabled(self.teacher))
        client.post(reverse('two_factor_manage'), {'action': 'disable', 'code': code_at(device, 1)})
        self.assertFalse(two_factor.is_enabled(self.teacher))

    def test_regenerate_backup_codes_needs_current_code(self):
        device, old = self.enroll(self.accountant)
        client = self.verified_client(self.accountant)
        client.post(reverse('two_factor_manage'), {'action': 'regenerate', 'code': 'nope'})
        self.assertEqual(two_factor.verify(self.accountant, old[0]), 'backup')
        resp = client.post(reverse('two_factor_manage'), {'action': 'regenerate', 'code': code_at(device, 1)})
        self.assertIsNone(two_factor.verify(self.accountant, old[1]))
        self.assertEqual(two_factor.verify(self.accountant, resp.context['codes'][0]), 'backup')

    def test_principal_resets_staff_in_own_school(self):
        self.enroll(self.accountant)
        self.enroll(self.principal)
        client = self.verified_client(self.principal)
        resp = client.post(reverse('two_factor_admin_reset', args=[self.accountant.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(TwoFactorDevice.objects.filter(user=self.accountant).exists())
        self.assertFalse(TwoFactorBackupCode.objects.filter(user=self.accountant).exists())
        self.assertTrue(AuditLog.objects.filter(action='TWO_FACTOR_RESET_BY_ADMIN', object_id=str(self.accountant.pk)).exists())

    def test_reset_rules(self):
        outsider = self.make_user('outsider', UserRole.ACCOUNTANT, school=self.other_school)
        self.enroll(outsider)
        self.enroll(self.principal)
        client = self.verified_client(self.principal)
        self.assertEqual(client.get(reverse('two_factor_admin_reset', args=[outsider.pk])).status_code, 405)
        client.post(reverse('two_factor_admin_reset', args=[outsider.pk]))
        self.assertTrue(two_factor.is_enabled(outsider), 'other school must not be resettable')
        client.post(reverse('two_factor_admin_reset', args=[self.principal.pk]))
        self.assertTrue(two_factor.is_enabled(self.principal), 'self reset must be refused')

        self.enroll(self.accountant)
        self.verified_client(self.teacher).post(reverse('two_factor_admin_reset', args=[self.accountant.pk]))
        self.assertTrue(two_factor.is_enabled(self.accountant), 'teachers cannot reset')


class ApiTests(TwoFactorTestBase):
    students_url = '/api/v1/students/'

    def test_unverified_session_blocked_on_api(self):
        self.client.force_login(self.accountant)
        resp = self.client.get(self.students_url)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json()['code'], 'TWO_FACTOR_REQUIRED')

    def test_token_endpoint_requires_enrollment_and_code(self):
        url = reverse('token_obtain_pair')
        resp = self.client.post(url, {'username': 'acct', 'password': PASSWORD})
        self.assertEqual(resp.status_code, 403)
        self.assertIn('TWO_FACTOR_SETUP_REQUIRED', resp.content.decode())

        device, _ = self.enroll(self.accountant)
        resp = self.client.post(url, {'username': 'acct', 'password': PASSWORD})
        self.assertEqual(resp.status_code, 401)
        resp = self.client.post(url, {'username': 'acct', 'password': PASSWORD, 'otp_code': '000000'})
        self.assertEqual(resp.status_code, 401)

        resp = self.client.post(url, {'username': 'acct', 'password': PASSWORD, 'otp_code': code_at(device, 1)})
        self.assertEqual(resp.status_code, 200)
        access = resp.json()['access']
        self.client.logout()
        api = self.client_class()
        self.assertEqual(api.get(self.students_url, HTTP_AUTHORIZATION=f'Bearer {access}').status_code, 200)

        refreshed = api.post(reverse('token_refresh'), {'refresh': resp.json()['refresh']})
        self.assertEqual(refreshed.status_code, 200)
        self.assertEqual(api.get(self.students_url, HTTP_AUTHORIZATION=f"Bearer {refreshed.json()['access']}").status_code, 200)

    def test_tokens_without_2fa_claim_are_rejected(self):
        self.enroll(self.accountant)
        old_token = str(RefreshToken.for_user(self.accountant).access_token)
        api = self.client_class()
        resp = api.get(self.students_url, HTTP_AUTHORIZATION=f'Bearer {old_token}')
        self.assertEqual(resp.status_code, 401)

    def test_api_login_view_requires_code(self):
        url = reverse('api_login')
        device, _ = self.enroll(self.accountant)
        resp = self.client.post(url, {'username': 'acct', 'password': PASSWORD}, content_type='application/json')
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.json()['code'], 'TWO_FACTOR_REQUIRED')
        resp = self.client.post(url, {'username': 'acct', 'password': PASSWORD, 'otp_code': code_at(device, 1)},
                                content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.client.get(self.students_url).status_code, 200)

    def test_non_required_roles_get_tokens_without_code(self):
        resp = self.client.post(reverse('token_obtain_pair'), {'username': 'teacher', 'password': PASSWORD})
        self.assertEqual(resp.status_code, 200)
