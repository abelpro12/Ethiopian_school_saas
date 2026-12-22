"""Template rules that keep small UI defects from coming back."""
import datetime
import json
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from apps.academics.models import AcademicYear, Grade, Section, Stream
from apps.academics.templatetags.common_tags import grade_label
from apps.accounts.models import User, UserRole
from apps.enrollment.models import StudentEnrollment
from apps.students.models import StudentProfile
from apps.tenants.models import School, SchoolStatus

TEMPLATES = Path(settings.BASE_DIR) / 'templates'


def sources():
    for path in TEMPLATES.rglob('*.html'):
        yield path.relative_to(TEMPLATES).as_posix(), path.read_text(encoding='utf-8')


class TemplateRulesTests(SimpleTestCase):
    def test_icon_only_buttons_and_links_have_a_name(self):
        icon_only = re.compile(r'<(a|button)\b((?:[^>"]|"[^"]*")*)>\s*(?:<i\b[^>]*></i>\s*)+</\1>')
        bad = [(name, m[0][:80]) for name, text in sources() for m in icon_only.finditer(text)
               if not re.search(r'aria-label|title=', m[2])]
        self.assertEqual(bad, [])

    def test_no_data_is_printed_raw_into_scripts(self):
        bad = [name for name, text in sources()
               for script in re.findall(r'<script.*?</script>', text, re.S) if '|safe' in script]
        self.assertEqual(bad, [], 'use json_script instead of |safe')

    def test_bundled_libraries_are_not_loaded_from_outside(self):
        outside = re.compile(r'https://(cdn\.tailwindcss\.com|cdnjs\.cloudflare\.com/ajax/libs/font-awesome|'
                             r'cdn\.jsdelivr\.net/npm/alpinejs)')
        self.assertEqual([name for name, text in sources() if outside.search(text)], [])


    def test_scripts_do_not_read_the_httponly_csrf_cookie(self):
        # CSRF_COOKIE_HTTPONLY hides it from scripts, so a page relying on it alone gets a 403.
        self.assertTrue(settings.CSRF_COOKIE_HTTPONLY)
        bad = [name for name, text in sources()
               if re.search(r'''(csrftoken=|getCookie\(["']csrftoken["']\)(?! \|\| "\{\{ csrf_token))''', text)]
        self.assertEqual(bad, [])

    def test_grade_label_never_doubles_the_word(self):
        self.assertEqual([grade_label(n) for n in ('9', 'Grade 9', 'KG 1', None)], ['Grade 9', 'Grade 9', 'KG 1', ''])
        self.assertEqual([name for name, text in sources() if re.search(r'Grade \{\{ *[a-z_.]*grade\.name *\}\}', text)], [])


class UnsafeNamesTests(TestCase):
    def test_hair_scanner_escapes_student_names(self):
        school = School.objects.create(name='Sweep', code='SWP', subdomain='swp', status=SchoolStatus.ACTIVE)
        admin = User.objects.create_user(username='swp_admin', password='x', school=school,
                                         role=UserRole.SCHOOL_ADMIN, must_change_password=False)
        student = User.objects.create_user(username='swp_stu', password='x', school=school, role=UserRole.STUDENT)
        evil = '</script><b>x'
        profile = StudentProfile.objects.create(school=school, user=student, student_id='SWP-1', first_name=evil)
        year = AcademicYear.objects.create(
            school=school, name='2019 E.C.', ethiopian_year=2019, is_active=True,
            gregorian_start_date=datetime.date(2026, 9, 11), gregorian_end_date=datetime.date(2027, 7, 7))
        grade = Grade.objects.create(school=school, name='Grade 10', level=10)
        stream = Stream.objects.create(school=school, name='General', code='GEN')
        section = Section.objects.create(school=school, grade=grade, stream=stream, name='10A')
        StudentEnrollment.objects.create(school=school, student=profile, academic_year=year, grade=grade,
                                         stream=stream, section=section)
        self.client.force_login(admin)
        page = self.client.get('/discipline/hair-check/').content.decode()
        self.assertNotIn(evil, page)
        data = re.search(r'<script id="studentsDataJson"[^>]*>(.*?)</script>', page, re.S)[1]
        self.assertTrue(any(evil in s['full_name'] for s in json.loads(data)))

    def test_report_card_preview_handles_missing_values(self):
        school = School.objects.create(name='Sweep2', code='SW2', subdomain='sw2', status=SchoolStatus.ACTIVE)
        admin = User.objects.create_user(username='sw2_admin', password='x', school=school,
                                         role=UserRole.SCHOOL_ADMIN, must_change_password=False)
        self.client.force_login(admin)
        self.assertContains(self.client.get('/communication/report-cards-sms/'), 'id="previewSample"')
