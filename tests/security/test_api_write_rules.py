"""API write rules for marks and invoices match the web workflows (locks, assignments, approval, audit)."""
import datetime
from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from apps.academics.models import PeriodStatus
from apps.accounts.models import User, UserRole
from apps.assessments.models import MarkEntryLock, MarkStatus
from apps.audit.models import AuditLog
from apps.finance.models import StudentInvoice
from tests.security import test_role_access_policy as role_policy


class ApiWriteRuleTests(TestCase):
    setUpTestData = classmethod(role_policy.RoleAccessPolicyTests.setUpTestData.__func__)

    def api(self, role=None, user=None):
        client = APIClient()
        client.force_authenticate(user or self.users[role])
        return client

    def setUp(self):
        self.mark = self.marks[self.other.pk]
        self.component = self.mark.assessment_component
        self.url = f'/api/v1/marks/{self.mark.pk}/'

    def test_assigned_teacher_edit_is_saved_with_author_and_audit(self):
        resp = self.api(UserRole.TEACHER).patch(self.url, {'mark_value': 61}, format='json')
        self.assertEqual(resp.status_code, 200)
        self.mark.refresh_from_db()
        self.assertEqual(self.mark.entered_by, self.users[UserRole.TEACHER])
        log = AuditLog.objects.get(action='MARK_API_UPDATE', object_id=str(self.mark.pk))
        self.assertEqual(log.before_value['mark_value'], '50.00')

    def test_unassigned_teacher_is_refused(self):
        stranger = User.objects.create_user(username='pol_teacher2', password='x', school=self.school,
                                            role=UserRole.TEACHER, must_change_password=False)
        resp = self.api(user=stranger).patch(self.url, {'mark_value': 99}, format='json')
        self.assertEqual(resp.status_code, 403)
        self.mark.refresh_from_db()
        self.assertEqual(self.mark.mark_value, Decimal('50'))

    def test_teacher_cannot_publish_or_approve(self):
        for status in (MarkStatus.PUBLISHED, MarkStatus.APPROVED, MarkStatus.LOCKED):
            with self.subTest(status=status):
                resp = self.api(UserRole.TEACHER).patch(self.url, {'status': status}, format='json')
                self.assertEqual(resp.status_code, 403)
        self.assertEqual(self.api(UserRole.TEACHER).patch(self.url, {'status': 'SUBMITTED'}, format='json').status_code, 200)

    def test_published_mark_frozen_for_teacher_not_for_principal(self):
        type(self.mark).objects.filter(pk=self.mark.pk).update(status=MarkStatus.PUBLISHED)
        self.assertEqual(self.api(UserRole.TEACHER).patch(self.url, {'mark_value': 70}, format='json').status_code, 403)
        self.assertEqual(self.api(UserRole.TEACHER).delete(self.url).status_code, 403)
        self.assertEqual(self.api(UserRole.PRINCIPAL).patch(self.url, {'mark_value': 70}, format='json').status_code, 200)

    def test_admin_lock_blocks_teacher(self):
        MarkEntryLock.objects.create(school=self.school, is_active=True, section=self.mark.enrollment.section)
        self.assertEqual(self.api(UserRole.TEACHER).patch(self.url, {'mark_value': 70}, format='json').status_code, 403)
        self.assertEqual(self.api(UserRole.PRINCIPAL).patch(self.url, {'mark_value': 70}, format='json').status_code, 200)

    def test_locked_term_blocks_everyone(self):
        period = self.component.period
        period.status = PeriodStatus.LOCKED
        period.save(update_fields=['status'])
        for role in (UserRole.TEACHER, UserRole.PRINCIPAL):
            with self.subTest(role=role):
                self.assertEqual(self.api(role).patch(self.url, {'mark_value': 70}, format='json').status_code, 403)

    def test_mark_above_maximum_rejected(self):
        resp = self.api(UserRole.PRINCIPAL).patch(self.url, {'mark_value': float(self.component.max_marks) + 1}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_delete_is_audited(self):
        self.assertEqual(self.api(UserRole.PRINCIPAL).delete(self.url).status_code, 204)
        self.assertTrue(AuditLog.objects.filter(action='MARK_API_DELETE', object_id=str(self.mark.pk)).exists())

    def test_invoice_payment_fields_are_read_only(self):
        invoice = StudentInvoice.objects.create(
            school=self.school, student=self.other, academic_year=self.component.academic_year,
            invoice_number='INV-API-1', total_amount=Decimal('1000'), due_date=datetime.date(2030, 1, 1),
        )
        resp = self.api(UserRole.ACCOUNTANT).patch(
            f'/api/v1/invoices/{invoice.pk}/',
            {'paid_amount': '1000', 'discount_amount': '500', 'status': 'PAID', 'total_amount': '1200'}, format='json')
        self.assertEqual(resp.status_code, 200)
        invoice.refresh_from_db()
        self.assertEqual(invoice.paid_amount, Decimal('0'))
        self.assertEqual(invoice.discount_amount, Decimal('0'))
        self.assertNotEqual(invoice.status, 'PAID')
        self.assertEqual(invoice.total_amount, Decimal('1200'))
        self.assertTrue(AuditLog.objects.filter(action='INVOICE_API_UPDATE', object_id=str(invoice.pk)).exists())
