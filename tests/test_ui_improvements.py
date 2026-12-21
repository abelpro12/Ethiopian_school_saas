"""UI fixes: money formatting, empty states, page titles, student directory paging, compression,
and what each role sees in the top bar."""
import gzip
from decimal import Decimal

from django.template import Context, Template
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from apps.academics.templatetags.common_tags import money
from apps.accounts.models import User, UserRole
from apps.parents.models import GuardianRelationship, ParentProfile
from apps.students import views as student_views
from apps.students.models import StudentProfile
from apps.tenants.models import School, SchoolStatus


class MoneyFilterTests(SimpleTestCase):
    def test_thousands_separators_and_decimals(self):
        self.assertEqual(money(55000), '55,000.00')
        self.assertEqual(money(Decimal('1234567.5')), '1,234,567.50')
        self.assertEqual(money('9000'), '9,000.00')
        self.assertEqual(money(6000, 0), '6,000')

    def test_empty_and_bad_values(self):
        self.assertEqual(money(None), '0.00')
        self.assertEqual(money(''), '0.00')
        self.assertEqual(money('n/a'), 'n/a')
        self.assertTrue(money(Decimal('NaN')).is_nan())

    def test_available_in_every_template_without_load(self):
        self.assertEqual(Template('ETB {{ x|money }}').render(Context({'x': 1500})), 'ETB 1,500.00')


class RolePagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name='UI School', code='UIS', subdomain='uis', status=SchoolStatus.ACTIVE)
        mk = lambda name, role: User.objects.create_user(  # noqa: E731
            username=name, password='x', school=cls.school, role=role, must_change_password=False)
        cls.admin = mk('ui_admin', UserRole.SCHOOL_ADMIN)
        cls.teacher = mk('ui_teacher', UserRole.TEACHER)
        cls.student_user = mk('ui_student', UserRole.STUDENT)
        cls.parent_user = mk('ui_parent', UserRole.PARENT)
        cls.student = StudentProfile.objects.create(school=cls.school, user=cls.student_user, student_id='UIS-1',
                                                    first_name='Abebe')
        parent = ParentProfile.objects.create(school=cls.school, user=cls.parent_user, phone='0911000009')
        GuardianRelationship.objects.create(school=cls.school, parent=parent, student=cls.student)

    def get(self, user, url):
        self.client.force_login(user)
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200, url)
        return resp.content.decode()

    def test_no_attendance_says_so_instead_of_a_percentage(self):
        self.assertIn('No records yet', self.get(self.student_user, reverse('student_portal')))
        self.assertIn('No records yet', self.get(self.parent_user, reverse('parent_portal')))
        admin_page = self.get(self.admin, reverse('admin_dashboard'))
        self.assertIn('No records yet', admin_page)
        self.assertNotIn('0.0%', admin_page)

    def test_students_and_parents_do_not_get_the_staff_search(self):
        self.assertNotIn('openSearchModal()"', self.get(self.student_user, reverse('student_portal')))
        self.assertNotIn('openSearchModal()"', self.get(self.parent_user, reverse('parent_portal')))
        self.assertIn('openSearchModal()"', self.get(self.admin, reverse('admin_dashboard')))

    def test_system_health_link_only_for_platform_staff(self):
        health = reverse('health_check')
        self.assertNotIn(f'href="{health}"', self.get(self.admin, reverse('admin_dashboard')))
        self.assertNotIn(f'href="{health}"', self.get(self.student_user, reverse('student_portal')))

    def test_teacher_gets_mark_entry_shortcut(self):
        self.assertIn(reverse('assessments:mark_entry'), self.get(self.teacher, reverse('teacher_portal')))

    def test_titles_name_the_school(self):
        for user, url in [(self.admin, reverse('students:lifecycle')), (self.admin, reverse('finance:dashboard')),
                          (self.admin, reverse('students:admissions'))]:
            title = self.get(user, url).split('<title>')[1].split('</title>')[0].strip()
            self.assertTrue(title.endswith('UI School'), f'{url}: {title!r}')
            self.assertNotIn('<', title)

    def test_portal_titles_never_end_with_an_empty_separator(self):
        for user, url in [(self.student_user, reverse('student_portal')), (self.parent_user, reverse('parent_portal'))]:
            title = self.get(user, url).split('<title>')[1].split('</title>')[0].strip()
            self.assertFalse(title.endswith('|'), f'{url}: {title!r}')

    def test_no_vendor_jargon_on_school_pages(self):
        for user, url in [(self.admin, reverse('admin_dashboard')), (self.student_user, reverse('student_portal'))]:
            self.assertNotIn('SaaS', self.get(user, url))
        self.client.logout()
        self.assertNotIn('SaaS', self.client.get(reverse('login')).content.decode())


class StudentDirectoryPagingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name='Big School', code='BIG', subdomain='big', status=SchoolStatus.ACTIVE)
        cls.admin = User.objects.create_user(username='big_admin', password='x', school=cls.school,
                                             role=UserRole.SCHOOL_ADMIN, must_change_password=False)
        for i in range(student_views.STUDENT_DIRECTORY_PAGE_SIZE + 5):
            user = User.objects.create(username=f'big_stu_{i:03d}', school=cls.school, role=UserRole.STUDENT)
            StudentProfile.objects.create(school=cls.school, user=user, student_id=f'BIG-{i:03d}',
                                          first_name=f'Student{i:03d}')

    def setUp(self):
        self.client.force_login(self.admin)

    def test_first_page_is_capped_and_links_to_the_next(self):
        resp = self.client.get(reverse('students:lifecycle'))
        self.assertEqual(len(resp.context['students']), student_views.STUDENT_DIRECTORY_PAGE_SIZE)
        self.assertContains(resp, 'Page 1 of 2')
        self.assertContains(resp, 'page=2')

    def test_last_page_keeps_the_filters(self):
        resp = self.client.get(reverse('students:lifecycle'), {'status': 'ALL', 'q': 'Student', 'page': 2})
        self.assertEqual(len(resp.context['students']), 5)
        self.assertContains(resp, 'status=ALL&amp;q=Student&amp;page=1')

    def test_bad_page_number_falls_back(self):
        resp = self.client.get(reverse('students:lifecycle'), {'page': 'abc'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['page_obj'].number, 1)


class CompressionTests(TestCase):
    @override_settings(TWO_FACTOR_ENFORCED=False)
    def test_pages_are_gzipped_when_the_browser_accepts_it(self):
        resp = self.client.get(reverse('login'), HTTP_ACCEPT_ENCODING='gzip')
        self.assertEqual(resp.get('Content-Encoding'), 'gzip')
        self.assertIn(b'<title>', gzip.decompress(resp.content))
