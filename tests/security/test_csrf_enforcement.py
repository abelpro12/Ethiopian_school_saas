"""CSRF is enforced on login, online-exam autosave/proctoring, video attendance and the public contact form."""
import json

from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User, UserRole
from apps.examinations.models import AttemptStatus, ExamProctoringLog, StudentAnswer, StudentExamAttempt
from apps.schools.models import SchoolContactMessage
from apps.tenants.models import School, SchoolStatus
from apps.video_calls.models import MeetingAttendance, VideoMeeting
from tests.unit import test_online_examinations as exams

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'csrf-tests'}}


def csrf_client(host=None):
    """A client that enforces CSRF, plus the token it got from a real page load."""
    client = Client(enforce_csrf_checks=True, **({'HTTP_HOST': host} if host else {}))
    client.get(reverse('login'))
    return client, client.cookies['csrftoken'].value


class LoginCSRFTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name='Login School', code='LGN', subdomain='lgn', status=SchoolStatus.ACTIVE)
        cls.user = User.objects.create_user(username='csrf_login', password='Pass-1234!', school=cls.school,
                                            role=UserRole.STUDENT, must_change_password=False)

    def test_login_without_token_is_refused_with_a_friendly_redirect(self):
        client = Client(enforce_csrf_checks=True)
        resp = client.post(reverse('login'), {'username': 'csrf_login', 'password': 'Pass-1234!'}, follow=True)
        self.assertEqual(resp.redirect_chain[0][0], reverse('login'))
        self.assertContains(resp, 'sign-in page expired')
        self.assertNotIn('_auth_user_id', client.session)

    def test_login_with_token_works(self):
        client, token = csrf_client()
        client.post(reverse('login'), {'username': 'csrf_login', 'password': 'Pass-1234!', 'csrfmiddlewaretoken': token})
        self.assertEqual(client.session['_auth_user_id'], str(self.user.pk))

    def test_login_page_renders_a_token(self):
        self.assertContains(self.client.get(reverse('login')), 'csrfmiddlewaretoken')


class ExamCSRFTests(TestCase):
    """Borrows the online-exam fixtures (not its tests)."""
    HOST = 'alpha.localhost'
    _exam_fixtures = exams.OnlineExaminationsTestSuite.setUp

    def setUp(self):
        self._exam_fixtures()
        self.attempt = StudentExamAttempt.objects.create(
            school=self.school, online_exam=self.online_exam, student=self.student_user,
            status=AttemptStatus.IN_PROGRESS, started_at=timezone.now())
        self.client, self.token = csrf_client(self.HOST)
        self.client.force_login(self.student_user)

    def save_answer(self, **headers):
        payload = {'attempt_id': str(self.attempt.id), 'question_id': str(self.q_mcq.id),
                   'selected_option_ids': [str(self.opt_mcq_2.id)]}
        return self.client.post(reverse('examinations:save_answer_api'), json.dumps(payload),
                                content_type='application/json', **headers)

    def log_event(self, **headers):
        payload = {'attempt_id': str(self.attempt.id), 'event_type': 'TAB_SWITCH', 'description': 'switched'}
        return self.client.post(reverse('examinations:log_proctoring_api'), json.dumps(payload),
                                content_type='application/json', **headers)

    def test_autosave_needs_token(self):
        resp = self.save_answer()
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json()['success'], False)    # JSON, so the exam page's script can read it
        self.assertFalse(StudentAnswer.objects.exists())
        self.assertEqual(self.save_answer(HTTP_X_CSRFTOKEN=self.token).status_code, 200)
        self.assertTrue(StudentAnswer.objects.filter(attempt=self.attempt).exists())

    def test_forged_proctoring_events_rejected(self):
        # Another website could otherwise log fake cheating events and get a student's exam auto-submitted.
        self.assertEqual(self.log_event().status_code, 403)
        self.assertFalse(ExamProctoringLog.objects.exists())
        self.assertEqual(self.log_event(HTTP_X_CSRFTOKEN=self.token).status_code, 200)
        self.assertEqual(ExamProctoringLog.objects.filter(attempt=self.attempt).count(), 1)

    def test_signed_out_requests_redirect_instead_of_crashing(self):
        client, token = csrf_client(self.HOST)
        resp = client.post(reverse('examinations:save_answer_api'), '{}', content_type='application/json',
                           HTTP_X_CSRFTOKEN=token)
        self.assertEqual(resp.status_code, 302)

    def test_exam_room_sends_the_token(self):
        page = self.client.get(reverse('examinations:student_room', args=[self.online_exam.id])).content.decode()
        self.assertIn('"csrfToken": "', page)
        self.assertEqual(page.count("'X-CSRFToken': this.examConfig.csrfToken"), 2)


class VideoAttendanceCSRFTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name='Video School', code='VID', subdomain='vid', status=SchoolStatus.ACTIVE)
        mk = lambda n: User.objects.create_user(username=n, password='x', school=cls.school,  # noqa: E731
                                                role=UserRole.TEACHER, must_change_password=False)
        cls.host, cls.other = mk('vid_host'), mk('vid_other')
        cls.meeting = VideoMeeting.objects.create(school=cls.school, title='Staff meeting', host=cls.host,
                                                  room_name='csrf-test-room', allow_guest_access=True)

    def setUp(self):
        self.client, self.token = csrf_client()
        self.client.force_login(self.host)

    def ping(self, body=None, **headers):
        return self.client.post(reverse('video_calls:api_attendance', args=[self.meeting.id]),
                                json.dumps(body or {'action': 'heartbeat'}), content_type='application/json', **headers)

    def test_needs_token(self):
        self.assertEqual(self.ping().status_code, 403)
        self.assertFalse(MeetingAttendance.objects.exists())
        self.assertEqual(self.ping(HTTP_X_CSRFTOKEN=self.token).status_code, 200)
        self.assertTrue(MeetingAttendance.objects.filter(user=self.host).exists())

    def test_cannot_update_someone_elses_attendance(self):
        theirs = MeetingAttendance.objects.create(school=self.school, meeting=self.meeting, user=self.other,
                                                  joined_at=timezone.now(), is_present=True)
        resp = self.ping({'action': 'leave', 'attendance_id': str(theirs.id)}, HTTP_X_CSRFTOKEN=self.token)
        self.assertEqual(resp.status_code, 403)
        theirs.refresh_from_db()
        self.assertIsNone(theirs.left_at)

    def test_malformed_attendance_id_is_not_a_server_error(self):
        resp = self.ping({'action': 'heartbeat', 'attendance_id': 'not-a-uuid'}, HTTP_X_CSRFTOKEN=self.token)
        self.assertLess(resp.status_code, 500)

    def test_guest_with_token_can_log_attendance(self):
        guest, token = csrf_client()
        resp = guest.post(reverse('video_calls:api_attendance', args=[self.meeting.id]),
                          json.dumps({'action': 'join', 'guest_name': 'Ato Guest'}), content_type='application/json',
                          HTTP_X_CSRFTOKEN=token)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(MeetingAttendance.objects.filter(is_guest=True, guest_name='Ato Guest').exists())

    def test_room_pages_send_the_token(self):
        from django.conf import settings
        for name in ('room.html', 'guest_room.html'):
            with open(settings.BASE_DIR / 'templates' / 'video_calls' / name, encoding='utf-8') as fh:
                self.assertIn("'X-CSRFToken': csrfToken", fh.read(), name)


@override_settings(CACHES=LOCMEM)
class ContactFormTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.sea = School.objects.create(name='Seattle Academy', code='SEA', subdomain='sea', status=SchoolStatus.ACTIVE)

    def setUp(self):
        cache.clear()
        self.client, self.token = csrf_client()

    def send(self, token=True, **overrides):
        data = {'sender_name': 'Parent', 'phone_number': '+251911000000', 'message': 'Admission question'}
        data.update(overrides)
        if token:
            data['csrfmiddlewaretoken'] = self.token
        return self.client.post(reverse('seattle_academy_contact_api'), data)

    def test_needs_token(self):
        self.assertEqual(self.send(token=False).status_code, 403)
        self.assertEqual(self.send().status_code, 200)
        self.assertEqual(SchoolContactMessage.objects.get().school, self.sea)

    def test_rate_limited_per_visitor(self):
        codes = [self.send().status_code for _ in range(7)]
        self.assertEqual(codes[:5], [200] * 5)
        self.assertEqual(codes[5:], [429, 429])
        self.assertEqual(SchoolContactMessage.objects.count(), 5)

    def test_too_long_rejected(self):
        self.assertEqual(self.send(message='x' * 5001).status_code, 400)
        self.assertFalse(SchoolContactMessage.objects.exists())

    def test_never_delivered_to_an_unrelated_school(self):
        School.objects.filter(pk=self.sea.pk).update(code='OLD')
        School.objects.create(name='Unrelated', code='UNR', subdomain='unr', status=SchoolStatus.ACTIVE)
        resp = self.send()
        self.assertEqual(resp.status_code, 503)
        self.assertFalse(SchoolContactMessage.objects.exists())
