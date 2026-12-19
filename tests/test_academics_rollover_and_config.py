"""Year-end rollover, next-year setup, and safety of the academics settings page."""
import datetime
from decimal import Decimal

from django.test import Client, TestCase
from django.urls import reverse

from apps.academics.models import (AcademicPeriod, AcademicYear, AcademicYearStatus, Grade, PromotionPolicy, Section,
                                   Stream, Subject)
from apps.academics.services import AcademicYearRolloverService, RolloverValidationError
from apps.accounts.models import User, UserRole
from apps.assessments.models import AcademicPeriodResult, AssessmentComponent, MarkStatus, StudentMark
from apps.enrollment.models import EnrollmentStatus, StudentEnrollment, SubjectEnrollment
from apps.students.models import StudentProfile
from apps.teachers.models import TeacherAssignment, TeacherProfile
from apps.tenants.models import School, SchoolStatus


class AcademicsBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name='Acad School', code='ACD', subdomain='acd', status=SchoolStatus.ACTIVE)
        cls.year = AcademicYear.objects.create(
            school=cls.school, name='2017', ethiopian_year=2017, is_active=True,
            gregorian_start_date=datetime.date(2024, 9, 11), gregorian_end_date=datetime.date(2025, 7, 7))
        cls.year.refresh_from_db()
        cls.next_year = AcademicYear.objects.create(
            school=cls.school, name='2018', ethiopian_year=2018, is_active=False,
            status=AcademicYearStatus.PLANNING, gregorian_start_date=datetime.date(2025, 9, 11), gregorian_end_date=datetime.date(2026, 7, 7))
        cls.period = AcademicPeriod.objects.create(
            school=cls.school, academic_year=cls.year, name='Semester 1',
            start_date=cls.year.gregorian_start_date, end_date=cls.year.gregorian_start_date + datetime.timedelta(days=120))
        cls.stream = Stream.objects.create(school=cls.school, name='General', code='GEN')
        cls.g9 = Grade.objects.create(school=cls.school, level=9, name='Grade 9')
        cls.g10 = Grade.objects.create(school=cls.school, level=10, name='Grade 10')
        cls.g12 = Grade.objects.create(school=cls.school, level=12, name='Grade 12')
        cls.s9 = Section.objects.create(school=cls.school, grade=cls.g9, stream=cls.stream, name='9-A')
        cls.s12 = Section.objects.create(school=cls.school, grade=cls.g12, stream=cls.stream, name='12-A')
        cls.math9 = Subject.objects.create(school=cls.school, grade=cls.g9, stream=cls.stream, name='Maths', code='M9')
        cls.math10 = Subject.objects.create(school=cls.school, grade=cls.g10, stream=cls.stream, name='Maths', code='M10')
        PromotionPolicy.objects.create(school=cls.school, minimum_average=50, minimum_attendance_percentage=75,
                                       maximum_failed_subjects=2, graduation_minimum_gpa=50)
        cls.admin = User.objects.create_user(username='acad_admin', password='x', school=cls.school,
                                             role=UserRole.SCHOOL_ADMIN, must_change_password=False)

    def enroll(self, n, grade, section, average):
        u = User.objects.create_user(username=f'acad_stu_{n}', password='x', school=self.school, role=UserRole.STUDENT)
        st = StudentProfile.objects.create(school=self.school, user=u, student_id=f'AC{n}', first_name=f'S{n}')
        e = StudentEnrollment.objects.create(school=self.school, academic_year=self.year, student=st, grade=grade,
                                             stream=self.stream, section=section, status=EnrollmentStatus.ACTIVE)
        AcademicPeriodResult.objects.create(school=self.school, enrollment=e, period=self.period,
                                            average_score=Decimal(average),
                                            results_json={'MATH': average, 'ENG': average, 'BIO': average})
        return e


class RolloverTests(AcademicsBase):
    def setUp(self):
        self.s10 = Section.objects.create(school=self.school, grade=self.g10, stream=self.stream, name='10-A')
        self.passing = self.enroll(1, self.g9, self.s9, 80)
        self.failing = self.enroll(2, self.g9, self.s9, 20)
        self.senior = self.enroll(3, self.g12, self.s12, 75)

    def rollover(self):
        return AcademicYearRolloverService.execute_rollover(self.school, self.year, self.next_year, admin_user=self.admin)

    def new_enrollment(self, old):
        return StudentEnrollment.objects.get(student=old.student, academic_year=self.next_year)

    def test_preflight_counts_draft_marks_and_missing_results(self):
        comp = AssessmentComponent.objects.create(school=self.school, academic_year=self.year, period=self.period,
                                                  subject=self.math9, name='Mid', weight=30, max_marks=30)
        StudentMark.objects.create(school=self.school, enrollment=self.passing, assessment_component=comp,
                                   mark_value=20, status=MarkStatus.DRAFT)
        self.enroll(4, self.g9, self.s9, 60)
        AcademicPeriodResult.objects.filter(enrollment__student__student_id='AC4').delete()
        pre = AcademicYearRolloverService.run_preflight_checks(self.school, self.year)
        self.assertEqual((pre['draft_marks_count'], pre['missing_results_count'], pre['is_ready']), (1, 1, False))

    def test_preview_summarises_without_moving_anyone(self):
        summary = AcademicYearRolloverService.preview_rollover(self.school, self.year, self.next_year)['summary']
        self.assertEqual(summary, {'total_students': 3, 'promoted': 1, 'retained': 1, 'graduated': 1, 'special_review': 0})
        self.assertFalse(StudentEnrollment.objects.filter(academic_year=self.next_year).exists())

    def test_rollover_promotes_retains_graduates_and_switches_year(self):
        res = self.rollover()
        self.assertEqual((res['promoted_count'], res['retained_count'], res['graduated_count']), (1, 1, 1))
        self.assertEqual(self.new_enrollment(self.passing).grade, self.g10)
        self.assertEqual(self.new_enrollment(self.failing).grade, self.g9)
        self.assertFalse(StudentEnrollment.objects.filter(student=self.senior.student, academic_year=self.next_year).exists())
        self.senior.student.refresh_from_db()
        self.assertEqual(self.senior.student.status, 'GRADUATED')
        self.assertTrue(SubjectEnrollment.objects.filter(enrollment=self.new_enrollment(self.passing),
                                                         subject=self.math10).exists())
        self.year.refresh_from_db(); self.next_year.refresh_from_db()
        self.assertEqual((self.year.is_active, self.year.status), (False, AcademicYearStatus.ARCHIVED))
        self.assertEqual((self.next_year.is_active, self.next_year.status), (True, AcademicYearStatus.ACTIVE))

    def test_draft_marks_block_rollover(self):
        comp = AssessmentComponent.objects.create(school=self.school, academic_year=self.year, period=self.period,
                                                  subject=self.math9, name='Mid', weight=30, max_marks=30)
        StudentMark.objects.create(school=self.school, enrollment=self.passing, assessment_component=comp,
                                   mark_value=20, status=MarkStatus.DRAFT)
        with self.assertRaisesMessage(RolloverValidationError, 'draft marks'):
            self.rollover()

    def test_missing_section_refuses_instead_of_dropping_students(self):
        self.s10.delete()
        with self.assertRaisesMessage(RolloverValidationError, 'Grade 10'):
            self.rollover()
        # Nothing half-done: everyone still active in the old year, which is still the active year
        self.assertEqual(StudentEnrollment.objects.filter(academic_year=self.year, status=EnrollmentStatus.ACTIVE).count(), 3)
        self.assertFalse(StudentEnrollment.objects.filter(academic_year=self.next_year).exists())
        self.year.refresh_from_db()
        self.assertTrue(self.year.is_active)

    def test_student_who_withdrew_after_preview_is_not_promoted(self):
        AcademicYearRolloverService.preview_rollover(self.school, self.year, self.next_year)
        StudentEnrollment.objects.filter(pk=self.passing.pk).update(status=EnrollmentStatus.WITHDRAWN)
        self.rollover()
        self.assertFalse(StudentEnrollment.objects.filter(student=self.passing.student, academic_year=self.next_year).exists())

    def test_rollover_still_works_if_year_was_archived_by_mistake(self):
        # Schools hit by the old "Add academic year" bug have an archived year that still has active students.
        AcademicYear.objects.filter(pk=self.year.pk).update(status=AcademicYearStatus.ARCHIVED, is_active=False)
        self.year.refresh_from_db()
        res = self.rollover()
        self.assertEqual(res['promoted_count'] + res['retained_count'] + res['graduated_count'], 3)

    def test_second_rollover_refused(self):
        self.rollover()
        self.year.refresh_from_db()
        with self.assertRaisesMessage(RolloverValidationError, 'already archived'):
            AcademicYearRolloverService.execute_rollover(self.school, self.year, self.next_year)


class NextYearSetupTests(AcademicsBase):
    def test_provision_clones_periods_schemes_and_assignments_once(self):
        AssessmentComponent.objects.create(school=self.school, academic_year=self.year, period=self.period,
                                           subject=self.math9, name='Final', weight=50, max_marks=50)
        tu = User.objects.create_user(username='acad_teacher', password='x', school=self.school, role=UserRole.TEACHER)
        tp = TeacherProfile.objects.create(school=self.school, user=tu, employee_id='AT1')
        TeacherAssignment.objects.create(school=self.school, academic_year=self.year, teacher=tp,
                                         subject=self.math9, section=self.s9)
        target, created, summary = AcademicYearRolloverService.auto_provision_next_academic_year(self.school, self.year)
        self.assertEqual(target, self.next_year)          # reuses the existing 2018 year, doesn't duplicate it
        self.assertFalse(created)
        self.assertTrue(AcademicPeriod.objects.filter(academic_year=target).exists())
        self.assertTrue(AssessmentComponent.objects.filter(academic_year=target, subject=self.math9, name='Final').exists())
        self.assertTrue(TeacherAssignment.objects.filter(academic_year=target, teacher=tp, section=self.s9).exists())
        _, _, again = AcademicYearRolloverService.auto_provision_next_academic_year(self.school, self.year)
        self.assertEqual((again['components_created'], again['teacher_assignments_created']), (0, 0))


class ConfigPageSafetyTests(AcademicsBase):
    def setUp(self):
        self.client.force_login(self.admin)

    def post(self, **data):
        return self.client.post(reverse('academics:config'), data, follow=True)

    def test_cannot_delete_grade_section_subject_or_period_with_student_records(self):
        e = self.enroll(1, self.g9, self.s9, 70)
        comp = AssessmentComponent.objects.create(school=self.school, academic_year=self.year, period=self.period,
                                                  subject=self.math9, name='Mid', weight=30, max_marks=30)
        StudentMark.objects.create(school=self.school, enrollment=e, assessment_component=comp, mark_value=25)
        resp = self.post(action='delete_grade', grade_id=self.g9.pk)
        self.assertContains(resp, '1 student enrollments')
        self.post(action='delete_section', section_id=self.s9.pk)
        self.post(action='delete_subject', subject_id=self.math9.pk)
        self.post(action='delete_period', period_id=self.period.pk)
        for model, pk in ((Grade, self.g9.pk), (Section, self.s9.pk), (Subject, self.math9.pk),
                          (AcademicPeriod, self.period.pk)):
            self.assertTrue(model.objects.filter(pk=pk).exists(), model.__name__)
        self.assertEqual(StudentMark.objects.count(), 1)

    def test_adding_a_year_does_not_archive_the_running_year(self):
        self.post(action='add_academic_year', name='2019 E.C.', ethiopian_year='2019')
        new = AcademicYear.objects.get(school=self.school, ethiopian_year=2019)
        self.year.refresh_from_db()
        self.assertEqual((new.is_active, new.status), (False, AcademicYearStatus.PLANNING))
        self.assertEqual((self.year.is_active, self.year.status), (True, AcademicYearStatus.ACTIVE))

    def test_first_year_of_a_new_school_becomes_active(self):
        AcademicYear.objects.filter(school=self.school).update(is_active=False)
        self.post(action='add_academic_year', name='2019 E.C.', ethiopian_year='2019')
        self.assertTrue(AcademicYear.objects.get(school=self.school, ethiopian_year=2019).is_active)

    def test_unused_items_can_still_be_deleted(self):
        self.post(action='delete_subject', subject_id=self.math10.pk)
        self.post(action='delete_grade', grade_id=self.g10.pk)
        self.assertFalse(Grade.objects.filter(pk=self.g10.pk).exists())

    def test_settings_pages_require_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin)
        for url, data in ((reverse('academics:config'), {'action': 'delete_grade', 'grade_id': self.g10.pk}),
                          (reverse('academics:timetable'), {'action': 'add_period'}),
                          (reverse('academics:switch_calendar'), {'calendar_preference': 'GREGORIAN'})):
            self.assertEqual(csrf_client.post(url, data).status_code, 403, url)
        self.assertTrue(Grade.objects.filter(pk=self.g10.pk).exists())

    def test_timetable_form_includes_csrf_token(self):
        resp = self.client.get(reverse('academics:timetable'))
        self.assertEqual(resp.status_code, 200)
        self.assertGreaterEqual(resp.content.decode().count('csrfmiddlewaretoken'), 2)

    def test_teachers_cannot_change_settings(self):
        t = User.objects.create_user(username='acad_t2', password='x', school=self.school, role=UserRole.TEACHER,
                                     must_change_password=False)
        self.client.force_login(t)
        self.post(action='delete_grade', grade_id=self.g10.pk)
        self.assertTrue(Grade.objects.filter(pk=self.g10.pk).exists())
