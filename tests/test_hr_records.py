"""Staff contracts, payroll periods and performance reviews (HR pages)."""
import datetime

from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User, UserRole
from apps.hr.models import PayrollPeriod, StaffContract, StaffPerformanceReview
from apps.tenants.models import School, SchoolStatus


class HRRecordTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name='HR School', code='HRS', subdomain='hrs', status=SchoolStatus.ACTIVE)
        cls.other = School.objects.create(name='Other HR', code='OHR', subdomain='ohr', status=SchoolStatus.ACTIVE)
        mk = lambda name, role, school: User.objects.create_user(  # noqa: E731
            username=name, password='x', school=school, role=role, must_change_password=False, first_name=name.title())
        cls.hr = mk('hr_mgr', UserRole.HR_MANAGER, cls.school)
        cls.teacher = mk('hr_teacher', UserRole.TEACHER, cls.school)
        cls.student = mk('hr_student', UserRole.STUDENT, cls.school)
        cls.outsider = mk('other_teacher', UserRole.TEACHER, cls.other)

    def setUp(self):
        self.client.force_login(self.hr)

    def contract(self, user, start='2026-01-01', end='2026-12-31'):
        return self.client.post(reverse('hr:contracts'), {
            'staff_user': user.pk, 'contract_type': 'PERMANENT', 'start_date': start, 'end_date': end,
            'basic_salary': '9000', 'status': 'ACTIVE'})

    def review(self, user):
        return self.client.post(reverse('hr:performance'), {
            'staff_user': user.pk, 'review_date': '2026-06-01', 'rating': 4, 'strengths': 'Clear lessons',
            'areas_for_improvement': 'Marking speed', 'goals': 'Finish marking in a week', 'comments': ''})

    def test_contract_created_for_own_staff(self):
        resp = self.contract(self.teacher)
        self.assertRedirects(resp, reverse('hr:contracts'), fetch_redirect_response=False)
        c = StaffContract.objects.get()
        self.assertEqual((c.school, c.staff_user, str(c.basic_salary)), (self.school, self.teacher, '9000.00'))

    def test_contract_for_other_schools_staff_rejected(self):
        resp = self.contract(self.outsider)
        self.assertEqual(resp.status_code, 200)
        self.assertIn('staff_user', resp.context['form'].errors)
        self.assertFalse(StaffContract.objects.exists())

    def test_contract_for_a_student_rejected(self):
        self.contract(self.student)
        self.assertFalse(StaffContract.objects.exists())

    def test_contract_cannot_end_before_it_starts(self):
        resp = self.contract(self.teacher, start='2026-06-01', end='2026-01-01')
        self.assertIn('end_date', resp.context['form'].errors)
        self.assertFalse(StaffContract.objects.exists())

    def test_staff_dropdown_lists_only_this_schools_staff(self):
        choices = list(self.client.get(reverse('hr:contracts')).context['form'].fields['staff_user'].queryset)
        self.assertIn(self.teacher, choices)
        self.assertNotIn(self.outsider, choices)
        self.assertNotIn(self.student, choices)

    def test_payroll_period_created_and_dates_checked(self):
        data = {'name': 'Tir 2018', 'start_date': '2026-01-09', 'end_date': '2026-02-07', 'working_days': 22,
                'deduct_absences': 'on', 'late_deduction_policy': 'GRACE_3'}
        self.client.post(reverse('hr:payroll_list'), data)
        p = PayrollPeriod.objects.get()
        self.assertEqual((p.school, p.working_days, p.start_date), (self.school, 22, datetime.date(2026, 1, 9)))
        resp = self.client.post(reverse('hr:payroll_list'), dict(data, name='Bad', end_date='2025-12-01'))
        self.assertIn('end_date', resp.context['form'].errors)
        self.assertEqual(PayrollPeriod.objects.count(), 1)

    def test_performance_review_records_reviewer(self):
        self.review(self.teacher)
        r = StaffPerformanceReview.objects.get()
        self.assertEqual((r.school, r.staff_user, r.reviewer, r.rating), (self.school, self.teacher, self.hr, 4))

    def test_review_for_other_schools_staff_rejected(self):
        self.review(self.outsider)
        self.assertFalse(StaffPerformanceReview.objects.exists())

    def test_teacher_cannot_open_hr_pages(self):
        self.client.force_login(self.teacher)
        self.contract(self.teacher)
        self.review(self.teacher)
        self.assertFalse(StaffContract.objects.exists())
        self.assertFalse(StaffPerformanceReview.objects.exists())
        self.assertNotEqual(self.client.get(reverse('hr:contracts')).status_code, 200)
