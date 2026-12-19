"""Promotion decisions, year-end moves, and the unpaid-fees access rule."""
import datetime
from decimal import Decimal

from django.test import TestCase

from apps.academics.models import AcademicPeriod, AcademicYear, Grade, PromotionPolicy, Section, Stream
from apps.accounts.models import User, UserRole
from apps.assessments.models import AcademicPeriodResult
from apps.attendance.models import AttendanceRecord, AttendanceStatus
from apps.enrollment.models import EnrollmentStatus, PromotionDecisionType, StudentEnrollment
from apps.enrollment.services import PromotionEvaluationEngine
from apps.finance.models import InvoiceStatus, StudentInvoice
from apps.finance.services import check_financial_access_allowed
from apps.schools.models import SchoolSetting
from apps.students.models import StudentProfile
from apps.tenants.models import School, SchoolStatus


class PromotionBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name='Promo School', code='PRM', subdomain='prm', status=SchoolStatus.ACTIVE)
        cls.year = AcademicYear.objects.create(
            school=cls.school, name='2016', ethiopian_year=2016,
            gregorian_start_date=datetime.date(2023, 9, 11), gregorian_end_date=datetime.date(2024, 7, 7))
        cls.next_year = AcademicYear.objects.create(
            school=cls.school, name='2017', ethiopian_year=2017,
            gregorian_start_date=datetime.date(2024, 9, 11), gregorian_end_date=datetime.date(2025, 7, 7))
        cls.year.refresh_from_db()
        cls.period = AcademicPeriod.objects.create(
            school=cls.school, academic_year=cls.year, name='Sem 1',
            start_date=cls.year.gregorian_start_date, end_date=datetime.date(2024, 1, 30))
        cls.stream = Stream.objects.create(school=cls.school, name='General', code='GEN')
        cls.g9 = Grade.objects.create(school=cls.school, level=9, name='Grade 9', stream_type='GEN')
        cls.g10 = Grade.objects.create(school=cls.school, level=10, name='Grade 10', stream_type='GEN')
        cls.g12 = Grade.objects.create(school=cls.school, level=12, name='Grade 12', stream_type='GEN')
        cls.s9 = Section.objects.create(school=cls.school, grade=cls.g9, stream=cls.stream, name='9-A')
        cls.s10 = Section.objects.create(school=cls.school, grade=cls.g10, stream=cls.stream, name='10-A')
        cls.s12 = Section.objects.create(school=cls.school, grade=cls.g12, stream=cls.stream, name='12-A')
        cls.policy = PromotionPolicy.objects.create(
            school=cls.school, minimum_average=50, minimum_attendance_percentage=75,
            maximum_failed_subjects=2, allow_conditional_promotion=True, graduation_minimum_gpa=50)
        cls.counter = 0

    def enroll(self, grade=None, section=None):
        type(self).counter += 1
        n = type(self).counter
        user = User.objects.create_user(username=f'promo_stu_{n}', password='x', school=self.school, role=UserRole.STUDENT)
        student = StudentProfile.objects.create(school=self.school, user=user, student_id=f'PRM-{n}', first_name=f'S{n}')
        return StudentEnrollment.objects.create(
            school=self.school, academic_year=self.year, student=student,
            grade=grade or self.g9, stream=self.stream, section=section or self.s9)

    def result(self, enrollment, average, subjects):
        AcademicPeriodResult.objects.create(
            school=self.school, enrollment=enrollment, period=self.period,
            average_score=Decimal(str(average)), results_json=subjects)

    def attendance(self, enrollment, present, absent):
        day = datetime.date(2023, 10, 2)
        for i in range(present + absent):
            AttendanceRecord.objects.create(
                school=self.school, student=enrollment.student, section=enrollment.section,
                date=day + datetime.timedelta(days=i),
                status=AttendanceStatus.PRESENT if i < present else AttendanceStatus.ABSENT)


class PromotionDecisionTests(PromotionBase):
    def decide(self, enrollment):
        return PromotionEvaluationEngine.evaluate_student(enrollment, self.policy)

    def test_good_student_promoted_to_next_grade(self):
        e = self.enroll()
        self.result(e, 78, {'ENG': 80, 'MATH': 76})
        d = self.decide(e)
        self.assertEqual(d.system_recommendation, PromotionDecisionType.PROMOTED)
        self.assertEqual(d.allocated_grade, self.g10)
        self.assertEqual(d.failed_subjects_count, 0)
        self.assertEqual(float(d.attendance_percentage), 100.0)

    def test_one_failed_subject_is_conditional(self):
        e = self.enroll()
        self.result(e, 60, {'ENG': 80, 'MATH': 40})
        d = self.decide(e)
        self.assertEqual(d.system_recommendation, PromotionDecisionType.PROMOTED_WITH_CONDITIONS)
        self.assertEqual(d.failed_subjects_json[0]['subject'], 'MATH')

    def test_too_many_failed_subjects_retained(self):
        e = self.enroll()
        self.result(e, 35, {'ENG': 30, 'MATH': 40, 'BIO': 20})
        d = self.decide(e)
        self.assertEqual(d.system_recommendation, PromotionDecisionType.RETAINED)
        self.assertEqual(d.allocated_grade, self.g9)

    def test_conditional_disabled_means_retained(self):
        policy = PromotionPolicy.objects.create(school=self.school, name='Strict', allow_conditional_promotion=False, is_active=False,
                                                maximum_failed_subjects=0)
        e = self.enroll()
        self.result(e, 60, {'ENG': 80, 'MATH': 40})
        d = PromotionEvaluationEngine.evaluate_student(e, policy)
        self.assertEqual(d.system_recommendation, PromotionDecisionType.RETAINED)

    def test_low_attendance_blocks_full_promotion(self):
        e = self.enroll()
        self.result(e, 85, {'ENG': 85})
        self.attendance(e, present=6, absent=4)   # 60% < 75%
        d = self.decide(e)
        self.assertEqual(float(d.attendance_percentage), 60.0)
        self.assertEqual(d.system_recommendation, PromotionDecisionType.PROMOTED_WITH_CONDITIONS)

    def test_grade12_graduates_or_is_retained(self):
        good, weak = self.enroll(self.g12, self.s12), self.enroll(self.g12, self.s12)
        self.result(good, 70, {'ENG': 70})
        self.result(weak, 45, {'ENG': 45})
        self.assertEqual(self.decide(good).system_recommendation, PromotionDecisionType.GRADUATED)
        self.assertEqual(self.decide(weak).system_recommendation, PromotionDecisionType.RETAINED)

    def test_reevaluation_updates_the_same_decision(self):
        e = self.enroll()
        self.result(e, 40, {'ENG': 40, 'MATH': 30, 'BIO': 20})
        first = self.decide(e)
        AcademicPeriodResult.objects.filter(enrollment=e).update(average_score=80, results_json={'ENG': 80})
        second = self.decide(e)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(second.system_recommendation, PromotionDecisionType.PROMOTED)

    def test_default_policy_created_when_none_active(self):
        PromotionPolicy.objects.filter(school=self.school).update(is_active=False)
        e = self.enroll()
        self.result(e, 70, {'ENG': 70})
        d = PromotionEvaluationEngine.evaluate_student(e)
        self.assertEqual(d.policy_used.name, 'Default Standard Policy')


class PromoteStudentTests(PromotionBase):
    def test_promote_moves_to_next_year_section(self):
        e = self.enroll()
        new = PromotionEvaluationEngine.promote_student(self.school, e, self.next_year, next_section=self.s10)
        e.refresh_from_db()
        self.assertEqual(e.status, EnrollmentStatus.PROMOTED)
        self.assertEqual((new.academic_year, new.grade, new.section, new.status),
                         (self.next_year, self.g10, self.s10, EnrollmentStatus.ACTIVE))

    def test_promoting_twice_does_not_duplicate(self):
        e = self.enroll()
        PromotionEvaluationEngine.promote_student(self.school, e, self.next_year, next_section=self.s10)
        PromotionEvaluationEngine.promote_student(self.school, e, self.next_year, next_section=self.s10)
        self.assertEqual(StudentEnrollment.objects.filter(student=e.student, academic_year=self.next_year).count(), 1)

    def test_grade12_graduates_without_new_enrollment(self):
        e = self.enroll(self.g12, self.s12)
        self.assertIsNone(PromotionEvaluationEngine.promote_student(self.school, e, self.next_year))
        e.refresh_from_db()
        self.assertEqual(e.status, EnrollmentStatus.GRADUATED)
        self.assertFalse(StudentEnrollment.objects.filter(student=e.student, academic_year=self.next_year).exists())


class UnpaidFeesAccessTests(PromotionBase):
    def setUp(self):
        self.student = self.enroll().student

    def invoice(self, status, days_from_today):
        return StudentInvoice.objects.create(
            school=self.school, student=self.student, academic_year=self.year, invoice_number=f'INV-{status}-{days_from_today}',
            total_amount=Decimal('500'), status=status, due_date=datetime.date.today() + datetime.timedelta(days=days_from_today))

    def restrict(self, key='restrict_report_card_for_unpaid', value='true'):
        SchoolSetting.objects.create(school=self.school, key=key, value=value)

    def test_allowed_when_school_does_not_restrict(self):
        self.invoice(InvoiceStatus.OVERDUE, -10)
        self.assertTrue(check_financial_access_allowed(self.student)[0])

    def test_blocked_with_overdue_invoice_when_restricted(self):
        self.restrict()
        self.invoice(InvoiceStatus.UNPAID, -1)
        allowed, reason = check_financial_access_allowed(self.student)
        self.assertFalse(allowed)
        self.assertIn('report card', reason)

    def test_not_blocked_before_due_date_or_when_paid(self):
        self.restrict()
        self.invoice(InvoiceStatus.UNPAID, 5)
        self.invoice(InvoiceStatus.PAID, -30)
        self.invoice(InvoiceStatus.CANCELLED, -30)
        self.assertTrue(check_financial_access_allowed(self.student)[0])

    def test_each_access_type_has_its_own_switch(self):
        self.restrict('restrict_certificate_download_for_unpaid')
        self.invoice(InvoiceStatus.PARTIALLY_PAID, -3)
        self.assertFalse(check_financial_access_allowed(self.student, 'CERTIFICATE')[0])
        self.assertTrue(check_financial_access_allowed(self.student, 'REPORT_CARD')[0])

    def test_setting_value_false_means_off(self):
        self.restrict(value='no')
        self.invoice(InvoiceStatus.OVERDUE, -3)
        self.assertTrue(check_financial_access_allowed(self.student)[0])
