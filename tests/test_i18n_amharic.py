"""Amharic interface: language switching, saved preference, and key pages rendering in both languages."""
from django.test import TestCase
from django.urls import reverse
from django.utils import translation

from apps.accounts.models import User, UserRole
from apps.parents.models import GuardianRelationship, ParentProfile
from apps.students.models import StudentProfile
from apps.tenants.models import School, SchoolStatus


class AmharicInterfaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name='Lang School', code='LNG', subdomain='lng', status=SchoolStatus.ACTIVE)
        cls.student_user = User.objects.create_user(username='lang_student', password='x', school=cls.school,
                                                    role=UserRole.STUDENT, must_change_password=False)
        cls.student = StudentProfile.objects.create(school=cls.school, user=cls.student_user, student_id='LNG-1', first_name='Abebe')
        cls.parent_user = User.objects.create_user(username='lang_parent', password='x', school=cls.school,
                                                   role=UserRole.PARENT, must_change_password=False)
        parent = ParentProfile.objects.create(school=cls.school, user=cls.parent_user, phone='0911000001')
        GuardianRelationship.objects.create(school=cls.school, parent=parent, student=cls.student)

    def tearDown(self):
        translation.activate('en')

    def test_catalog_is_compiled(self):
        with translation.override('am'):
            self.assertEqual(translation.gettext('Username'), 'የተጠቃሚ ስም')

    def test_login_page_english_by_default_and_amharic_by_cookie(self):
        resp = self.client.get(reverse('login'))
        self.assertContains(resp, 'Sign In to Dashboard')
        self.assertContains(resp, 'አማርኛ')  # switcher

        self.client.cookies['django_language'] = 'am'
        resp = self.client.get(reverse('login'))
        self.assertContains(resp, 'ወደ ዳሽቦርድ ይግቡ')
        self.assertContains(resp, 'የይለፍ ቃልዎን ረሱት?')
        self.assertNotContains(resp, 'Sign In to Dashboard')

    def test_anonymous_switch_sets_cookie(self):
        resp = self.client.post(reverse('set_language'), {'language': 'am', 'next': reverse('login')})
        self.assertRedirects(resp, reverse('login'), fetch_redirect_response=False)
        self.assertEqual(resp.cookies['django_language'].value, 'am')
        self.assertContains(self.client.get(reverse('forgot_password')), 'የተጠቃሚ ስም ወይም ኢሜይል')

    def test_signed_in_switch_is_saved_on_account(self):
        self.client.force_login(self.student_user)
        self.client.post(reverse('set_language'), {'language': 'am', 'next': '/'})
        self.student_user.refresh_from_db()
        self.assertEqual(self.student_user.language, 'am')

        # A new device without the cookie still gets the saved language.
        other = self.client_class()
        other.force_login(self.student_user)
        self.assertContains(other.get(reverse('student_portal')), 'የክፍል መርሐ ግብር')

    def test_invalid_language_ignored(self):
        self.client.force_login(self.student_user)
        self.client.post(reverse('set_language'), {'language': 'xx', 'next': '/'})
        self.student_user.refresh_from_db()
        self.assertEqual(self.student_user.language, '')

    def test_student_portal_in_both_languages(self):
        self.client.force_login(self.student_user)
        resp = self.client.get(reverse('student_portal'))
        self.assertContains(resp, 'Class Schedule')
        self.assertContains(resp, 'Welcome, ')
        User.objects.filter(pk=self.student_user.pk).update(language='am')
        resp = self.client.get(reverse('student_portal'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'የክፍል መርሐ ግብር')
        self.assertContains(resp, 'እንኳን ደህና መጡ፣')
        self.assertContains(resp, 'ውጣ')  # sidebar "Sign Out" from base.html

    def test_parent_portal_in_amharic(self):
        User.objects.filter(pk=self.parent_user.pk).update(language='am')
        self.client.force_login(self.parent_user)
        resp = self.client.get(reverse('parent_portal'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'የወላጅ ፖርታል')
        self.assertContains(resp, 'የክፍያ ደረሰኞች')
        self.assertContains(resp, 'Abebe')
