"""
Regression tests for role-based access control.

1. Every page restricted in core.permissions.roles is closed to STUDENT/PARENT.
2. No parameter-free page returns a server error for any role.
3. The REST API only lets students/parents read their own (or their children's)
   rows and never write.
4. Per-student documents (certificates, transcripts) are owner-only.
5. Actions with side effects (SMS reminders, timetable seeding) are POST-only.
"""
import datetime

from django.test import TestCase, override_settings
from django.urls import URLPattern, URLResolver, get_resolver, reverse
from rest_framework.test import APIClient

from apps.academics.models import AcademicPeriod, AcademicYear, Grade, Section, Stream, Subject
from apps.accounts.models import User, UserRole
from apps.assessments.models import AssessmentComponent, StudentMark
from apps.enrollment.models import StudentEnrollment
from apps.parents.models import GuardianRelationship, ParentProfile
from apps.students.models import StudentProfile
from apps.tenants.models import School, SchoolStatus
from core.permissions.roles import (
    LEARNERS, NAMESPACE_POLICY, PUBLIC_ROUTES, ROUTE_POLICY, allowed_roles_for,
)

# health/ and ready/ answer 503 by design when Redis or Celery is absent (as in tests);
# tests/test_health_checks.py covers them.
SKIP_PREFIXES = ('admin/', 'static/', 'media/', '__debug__', 'health/', 'ready/')
# Pages that legitimately do outbound work or are logout links.
NEVER_GET = {'logout'}


def _iter_routes(patterns, prefix='', ns=''):
    for p in patterns:
        if isinstance(p, URLResolver):
            new_ns = f'{ns}:{p.namespace}' if ns and p.namespace else (p.namespace or ns)
            yield from _iter_routes(p.url_patterns, prefix + str(p.pattern), new_ns)
        elif isinstance(p, URLPattern) and p.name:
            yield prefix + str(p.pattern), (f'{ns}:{p.name}' if ns else p.name)


def _param_free_routes():
    for route, name in _iter_routes(get_resolver().url_patterns):
        if route.startswith(SKIP_PREFIXES) or '<' in route or '(' in route or '^' in route:
            continue
        if name in NEVER_GET:
            continue
        yield name


@override_settings(AXES_ENABLED=False)
class RoleAccessPolicyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name='Policy School', code='POL', subdomain='pol', status=SchoolStatus.ACTIVE)
        cls.users = {
            role: User.objects.create_user(username=f'pol_{role.lower()}', password='x', school=cls.school, role=role)
            for role in UserRole.values if role != UserRole.SUPER_ADMIN
        }
        cls.users[UserRole.SUPER_ADMIN] = User.objects.create_user(username='pol_super', password='x', role=UserRole.SUPER_ADMIN)

        ay = AcademicYear.objects.create(
            school=cls.school, name='2016 POL', ethiopian_year=2016, is_active=True,
            gregorian_start_date=datetime.date(2023, 9, 11), gregorian_end_date=datetime.date(2024, 7, 7),
        )
        period = AcademicPeriod.objects.create(
            school=cls.school, academic_year=ay, name='Sem 1', start_date=ay.gregorian_start_date,
            end_date=datetime.date(2024, 1, 30),
        )
        grade = Grade.objects.create(school=cls.school, level=9, name='Grade 9', stream_type='GEN')
        stream = Stream.objects.create(school=cls.school, name='General', code='GEN')
        section = Section.objects.create(school=cls.school, grade=grade, stream=stream, name='9-A')
        subject = Subject.objects.create(school=cls.school, code='ENG', name='English', grade=grade, stream=stream)
        comp = AssessmentComponent.objects.create(
            school=cls.school, academic_year=ay, period=period, subject=subject, name='Midterm', weight=30.0,
        )
        from apps.teachers.models import TeacherAssignment, TeacherProfile
        tprof = TeacherProfile.objects.create(school=cls.school, user=cls.users[UserRole.TEACHER], employee_id='POL-T1')
        TeacherAssignment.objects.create(school=cls.school, academic_year=ay, teacher=tprof, subject=subject, section=section)

        cls.me = StudentProfile.objects.create(school=cls.school, user=cls.users[UserRole.STUDENT], student_id='POL-1', first_name='Me')
        other_user = User.objects.create_user(username='pol_other_student', password='x', school=cls.school, role=UserRole.STUDENT)
        cls.other = StudentProfile.objects.create(school=cls.school, user=other_user, student_id='POL-2', first_name='Other')

        parent_profile = ParentProfile.objects.create(school=cls.school, user=cls.users[UserRole.PARENT], phone='0911000000')
        GuardianRelationship.objects.create(school=cls.school, parent=parent_profile, student=cls.me)

        cls.marks = {}
        for student in (cls.me, cls.other):
            enr = StudentEnrollment.objects.create(
                school=cls.school, academic_year=ay, student=student, grade=grade, stream=stream, section=section,
            )
            cls.marks[student.pk] = StudentMark.objects.create(
                school=cls.school, enrollment=enr, assessment_component=comp, mark_value=50,
            )

    def _client(self, role):
        self.client.force_login(self.users[role])
        return self.client

    # 1 ----------------------------------------------------------------------
    def test_policy_routes_closed_to_students_and_parents(self):
        restricted = [n for n in _param_free_routes()
                      if (roles := allowed_roles_for(n)) is not None and not (roles & LEARNERS)]
        self.assertGreater(len(restricted), 30, 'policy should cover the admin pages')
        for role in (UserRole.STUDENT, UserRole.PARENT):
            client = self._client(role)
            for name in restricted:
                with self.subTest(role=role, url=name):
                    resp = client.get(reverse(name))
                    self.assertIn(resp.status_code, (302, 403, 405), f'{role} reached {name}')

    def test_policy_names_exist(self):
        """Catch typos: every URL name in the policy must exist."""
        all_names = {name for _, name in _iter_routes(get_resolver().url_patterns)}
        namespaces = {n.split(':')[0] for n in all_names if ':' in n}
        for name in list(ROUTE_POLICY) + list(PUBLIC_ROUTES):
            self.assertIn(name, all_names, f'unknown URL name in policy: {name}')
        for ns in NAMESPACE_POLICY:
            self.assertIn(ns, namespaces, f'unknown namespace in policy: {ns}')

    # 2 ----------------------------------------------------------------------
    def test_no_server_errors_for_any_role(self):
        names = list(_param_free_routes())
        for role in list(self.users) + [None]:
            self.client.logout()
            if role:
                self.client.force_login(self.users[role])
            for name in names:
                if name.endswith(('_send', '_send_api', 'trigger_payment_reminders', 'webhook')):
                    continue
                with self.subTest(role=role, url=name):
                    resp = self.client.get(reverse(name))
                    self.assertLess(resp.status_code, 500, f'{name} crashed for {role}')

    # 3 ----------------------------------------------------------------------
    def test_api_student_sees_only_own_marks_and_cannot_write(self):
        api = APIClient()
        api.force_authenticate(self.users[UserRole.STUDENT])
        ids = {row['id'] for row in api.get('/api/v1/marks/').json()['results']}
        self.assertEqual(ids, {self.marks[self.me.pk].pk})

        other_mark = self.marks[self.other.pk]
        self.assertEqual(api.get(f'/api/v1/marks/{other_mark.pk}/').status_code, 404)
        self.assertEqual(api.patch(f'/api/v1/marks/{other_mark.pk}/', {'mark_value': 99}, format='json').status_code, 403)
        self.assertEqual(api.delete(f'/api/v1/marks/{other_mark.pk}/').status_code, 403)
        other_mark.refresh_from_db()
        self.assertEqual(float(other_mark.mark_value), 50.0)

        students = {row['id'] for row in api.get('/api/v1/students/').json()['results']}
        self.assertEqual(students, {str(self.me.pk)})
        self.assertEqual(api.patch(f'/api/v1/students/{self.me.pk}/', {'first_name': 'X'}, format='json').status_code, 403)

    def test_api_parent_sees_only_children(self):
        api = APIClient()
        api.force_authenticate(self.users[UserRole.PARENT])
        ids = {row['id'] for row in api.get('/api/v1/marks/').json()['results']}
        self.assertEqual(ids, {self.marks[self.me.pk].pk})
        self.assertEqual(api.get('/api/v1/invoices/').status_code, 200)

    def test_api_non_academic_staff_cannot_read_marks(self):
        api = APIClient()
        api.force_authenticate(self.users[UserRole.LIBRARIAN])
        self.assertEqual(api.get('/api/v1/marks/').status_code, 403)

    def test_api_teacher_can_edit_marks(self):
        api = APIClient()
        api.force_authenticate(self.users[UserRole.TEACHER])
        mark = self.marks[self.other.pk]
        self.assertEqual(api.patch(f'/api/v1/marks/{mark.pk}/', {'mark_value': 60}, format='json').status_code, 200)

    # 4 ----------------------------------------------------------------------
    def test_student_documents_are_owner_only(self):
        for role, own, foreign in (
            (UserRole.STUDENT, self.me, self.other),
            (UserRole.PARENT, self.me, self.other),
        ):
            client = self._client(role)
            for name in ('download_enrollment_certificate_pdf', 'download_transfer_certificate_pdf'):
                with self.subTest(role=role, doc=name):
                    self.assertEqual(client.get(reverse(name, args=[foreign.pk])).status_code, 403)
                    self.assertEqual(client.get(reverse(name, args=[own.pk])).status_code, 200)

    def test_learners_cannot_update_transcript_settings(self):
        client = self._client(UserRole.STUDENT)
        url = reverse('official_transcript_html_view', args=[self.me.pk])
        resp = client.post(url, {'registrar_name': 'Hacker'})
        self.assertEqual(resp.status_code, 403)

    # 5 ----------------------------------------------------------------------
    def test_side_effect_actions_reject_get(self):
        client = self._client(UserRole.SCHOOL_ADMIN)
        for name in ('communication:trigger_payment_reminders', 'timetable:seed_sample'):
            with self.subTest(url=name):
                self.assertEqual(client.get(reverse(name)).status_code, 405)

    def test_non_academic_staff_cannot_download_student_documents(self):
        client = self._client(UserRole.LIBRARIAN)
        resp = client.get(reverse('download_transfer_certificate_pdf', args=[self.me.pk]))
        self.assertEqual(resp.status_code, 403)
        client = self._client(UserRole.REGISTRAR)
        resp = client.get(reverse('download_transfer_certificate_pdf', args=[self.me.pk]))
        self.assertEqual(resp.status_code, 200)

    def test_admin_dashboard_and_global_search_closed_to_learners(self):
        for role in (UserRole.STUDENT, UserRole.PARENT, UserRole.LIBRARIAN):
            client = self._client(role)
            with self.subTest(role=role):
                self.assertEqual(client.get(reverse('admin_dashboard')).status_code, 302)
        for role in (UserRole.STUDENT, UserRole.PARENT):
            client = self._client(role)
            with self.subTest(role=role):
                self.assertEqual(client.get(reverse('centralized_search_api'), {'q': 'Other'}).status_code, 403)
