"""Fees, invoice generation, recording/approving payments, and payment reminders."""
import datetime
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.test import TestCase
from django.urls import resolve, reverse

from apps.academics.models import AcademicYear, Grade, Section, Stream
from apps.accounts.models import User, UserRole
from apps.enrollment.models import EnrollmentStatus, StudentEnrollment
from apps.finance.models import (FeeCategory, FeeStructure, FinancialTransaction, InvoiceStatus,
                                 ManualPaymentAuthorization, ManualPaymentStatus, Payment, PaymentStatus,
                                 StudentInvoice, TransactionType)
from apps.finance.services_warnings import get_fee_warning_metrics, send_payment_due_warnings
from apps.payments.services import ChapaService
from apps.students.models import StudentProfile
from apps.tenants.models import School, SchoolStatus

TODAY = datetime.date.today()


class FinanceBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name='Fin School', code='FIN', subdomain='fin', status=SchoolStatus.ACTIVE)
        cls.other = School.objects.create(name='Other Fin', code='OFN', subdomain='ofn', status=SchoolStatus.ACTIVE)
        cls.year = AcademicYear.objects.create(
            school=cls.school, name='2018', ethiopian_year=2018,
            gregorian_start_date=datetime.date(2025, 9, 11), gregorian_end_date=datetime.date(2026, 7, 7))
        cls.stream = Stream.objects.create(school=cls.school, name='General', code='GEN')
        cls.g9 = Grade.objects.create(school=cls.school, level=9, name='Grade 9')
        cls.g10 = Grade.objects.create(school=cls.school, level=10, name='Grade 10')
        cls.s9 = Section.objects.create(school=cls.school, grade=cls.g9, stream=cls.stream, name='9-A')
        cls.s10 = Section.objects.create(school=cls.school, grade=cls.g10, stream=cls.stream, name='10-A')
        cls.accountant = cls.user('accountant', UserRole.ACCOUNTANT)
        cls.teacher = cls.user('fin_teacher', UserRole.TEACHER)
        cls.students = [cls.enroll(i, cls.g9 if i < 3 else cls.g10, cls.s9 if i < 3 else cls.s10) for i in range(4)]
        cls.tuition = FeeCategory.objects.create(school=cls.school, name='Tuition')
        cls.registration = FeeCategory.objects.create(school=cls.school, name='Registration')

    @classmethod
    def user(cls, username, role, school=None):
        return User.objects.create_user(username=username, password='x', school=school or cls.school, role=role,
                                        must_change_password=False, email=f'{username}@example.com')

    @classmethod
    def enroll(cls, i, grade, section):
        u = cls.user(f'fin_student_{i}', UserRole.STUDENT)
        st = StudentProfile.objects.create(school=cls.school, user=u, student_id=f'FS{i}', first_name=f'Stu{i}',
                                           phone=f'+2519110000{i:02d}')
        StudentEnrollment.objects.create(school=cls.school, academic_year=cls.year, student=st, grade=grade,
                                         stream=cls.stream, section=section, status=EnrollmentStatus.ACTIVE)
        return st

    def invoice(self, total='1000', status=InvoiceStatus.UNPAID, due_in_days=10, student=None, paid='0', number=None):
        student = student or self.students[0]
        return StudentInvoice.objects.create(
            school=self.school, student=student, academic_year=self.year, total_amount=Decimal(total),
            paid_amount=Decimal(paid), status=status, due_date=TODAY + datetime.timedelta(days=due_in_days),
            invoice_number=number or f'T-{StudentInvoice.objects.count() + 1}')

    def setUp(self):
        self.client.force_login(self.accountant)


class InvoiceGenerationTests(FinanceBase):
    def post(self, **data):
        return self.client.post(reverse('finance:dashboard'), data, follow=True)

    def structure(self, grade, category, amount):
        return FeeStructure.objects.create(school=self.school, academic_year=self.year, grade=grade,
                                           fee_category=category, amount=Decimal(amount), due_date=TODAY)

    def test_fee_structure_rejects_zero_or_negative(self):
        for bad in ('0', '-50', 'NaN'):
            self.post(action='add_structure', academic_year_id=self.year.pk, grade_id=self.g9.pk,
                      category_id=self.tuition.pk, amount=bad, due_date=TODAY.isoformat())
        self.assertFalse(FeeStructure.objects.exists())
        self.post(action='add_structure', academic_year_id=self.year.pk, grade_id=self.g9.pk,
                  category_id=self.tuition.pk, amount='2500', due_date=TODAY.isoformat())
        self.assertEqual(FeeStructure.objects.get().amount, Decimal('2500'))

    def test_generate_invoices_per_grade_with_items_and_ledger(self):
        self.structure(self.g9, self.tuition, '2500')
        self.structure(self.g9, self.registration, '1000')
        self.structure(self.g10, self.tuition, '3000')
        self.post(action='generate_invoices', academic_year_id=self.year.pk)
        self.assertEqual(StudentInvoice.objects.count(), 4)
        g9_inv = StudentInvoice.objects.get(student=self.students[0])
        self.assertEqual(g9_inv.total_amount, Decimal('3500'))
        self.assertEqual(g9_inv.items.count(), 2)
        self.assertEqual(StudentInvoice.objects.get(student=self.students[3]).total_amount, Decimal('3000'))
        debit = FinancialTransaction.objects.get(invoice=g9_inv)
        self.assertEqual((debit.transaction_type, debit.amount), (TransactionType.DEBIT, Decimal('3500')))

    def test_generating_twice_does_not_duplicate(self):
        self.structure(self.g9, self.tuition, '2500')
        self.post(action='generate_invoices', academic_year_id=self.year.pk)
        resp = self.post(action='generate_invoices', academic_year_id=self.year.pk)
        self.assertEqual(StudentInvoice.objects.count(), 3)
        self.assertContains(resp, 'already have an existing invoice')

    def test_each_fee_category_can_be_billed_separately(self):
        self.structure(self.g9, self.tuition, '2500')
        self.structure(self.g9, self.registration, '1000')
        self.post(action='generate_invoices', academic_year_id=self.year.pk, fee_category_id=self.tuition.pk,
                  billing_period='MESKEREM')
        self.post(action='generate_invoices', academic_year_id=self.year.pk, fee_category_id=self.registration.pk,
                  billing_period='MESKEREM')
        totals = sorted(StudentInvoice.objects.filter(student=self.students[0]).values_list('total_amount', flat=True))
        self.assertEqual(totals, [Decimal('1000'), Decimal('2500')])

    def test_failed_batch_leaves_no_partial_invoices(self):
        self.structure(self.g9, self.tuition, '2500')
        with mock.patch('apps.finance.discount_service.DiscountService.apply_discount_to_invoice',
                        side_effect=[None, RuntimeError('boom')]):
            resp = self.post(action='generate_invoices', academic_year_id=self.year.pk)
        self.assertContains(resp, 'Error generating invoices')
        self.assertFalse(StudentInvoice.objects.exists())

    def test_teacher_cannot_use_finance_dashboard(self):
        self.client.force_login(self.teacher)
        self.structure(self.g9, self.tuition, '2500')
        self.client.post(reverse('finance:dashboard'), {'action': 'generate_invoices', 'academic_year_id': self.year.pk})
        self.assertFalse(StudentInvoice.objects.exists())


class RecordPaymentTests(FinanceBase):
    def pay(self, invoice, amount):
        return self.client.post(reverse('finance:record_payment', args=[invoice.pk]),
                                {'amount': amount, 'method': 'CASH'}, follow=True)

    def test_partial_then_full_payment(self):
        inv = self.invoice('1000')
        self.pay(inv, '400')
        inv.refresh_from_db()
        self.assertEqual((inv.paid_amount, inv.status), (Decimal('400'), InvoiceStatus.PARTIALLY_PAID))
        self.pay(inv, '600')
        inv.refresh_from_db()
        self.assertEqual((inv.paid_amount, inv.status), (Decimal('1000'), InvoiceStatus.PAID))
        self.assertEqual(Payment.objects.filter(invoice=inv, status=PaymentStatus.SUCCESS).count(), 2)
        self.assertEqual(FinancialTransaction.objects.filter(invoice=inv, transaction_type=TransactionType.CREDIT).count(), 2)

    def test_overpayment_rejected(self):
        inv = self.invoice('1000', paid='900', status=InvoiceStatus.PARTIALLY_PAID)
        resp = self.pay(inv, '200')
        self.assertContains(resp, 'more than the remaining balance')
        inv.refresh_from_db()
        self.assertEqual(inv.paid_amount, Decimal('900'))
        self.assertFalse(Payment.objects.exists())

    def test_cancelled_invoice_rejected(self):
        inv = self.invoice('1000', status=InvoiceStatus.CANCELLED)
        self.pay(inv, '100')
        self.assertFalse(Payment.objects.exists())

    def test_bad_amounts_rejected(self):
        inv = self.invoice('1000')
        for bad in ('0', '-5', 'abc', 'Infinity'):
            self.pay(inv, bad)
        inv.refresh_from_db()
        self.assertEqual(inv.paid_amount, Decimal('0'))
        self.assertFalse(Payment.objects.exists())

    def test_other_school_invoice_not_found(self):
        stu_user = self.user('other_stu', UserRole.STUDENT, school=self.other)
        other_student = StudentProfile.objects.create(school=self.other, user=stu_user, student_id='O1', first_name='O')
        other_year = AcademicYear.objects.create(school=self.other, name='2018', ethiopian_year=2018,
                                                 gregorian_start_date=datetime.date(2025, 9, 11),
                                                 gregorian_end_date=datetime.date(2026, 7, 7))
        inv = StudentInvoice.objects.create(school=self.other, student=other_student, academic_year=other_year,
                                            total_amount=Decimal('500'), due_date=TODAY, invoice_number='O-1')
        resp = self.client.post(reverse('finance:record_payment', args=[inv.pk]), {'amount': '100'})
        self.assertEqual(resp.status_code, 404)

    def test_teacher_cannot_record_payments(self):
        inv = self.invoice('1000')
        self.client.force_login(self.teacher)
        self.pay(inv, '100')
        self.assertFalse(Payment.objects.exists())


class ManualApprovalTests(FinanceBase):
    def pending(self, amount='300'):
        inv = self.invoice('1000')
        payment = Payment.objects.create(school=self.school, invoice=inv, tx_ref=f'MAN-{Payment.objects.count()}',
                                         amount_paid=Decimal(amount), status=PaymentStatus.PENDING)
        auth = ManualPaymentAuthorization.objects.create(school=self.school, payment=payment, bank_reference='CBE-123')
        return inv, payment, auth

    def act(self, auth, action):
        return self.client.post(reverse('finance:approve_manual_payment', args=[auth.pk]), {'action': action}, follow=True)

    def test_approve_credits_invoice_once(self):
        inv, payment, auth = self.pending('300')
        self.act(auth, 'approve')
        resp = self.act(auth, 'approve')   # double click / second accountant
        self.assertContains(resp, 'already approved')
        inv.refresh_from_db(); payment.refresh_from_db(); auth.refresh_from_db()
        self.assertEqual(inv.paid_amount, Decimal('300'))
        self.assertEqual(inv.status, InvoiceStatus.PARTIALLY_PAID)
        self.assertEqual((payment.status, auth.status), (PaymentStatus.SUCCESS, ManualPaymentStatus.APPROVED))
        self.assertEqual(FinancialTransaction.objects.filter(invoice=inv).count(), 1)

    def test_cannot_reject_after_approval(self):
        inv, payment, auth = self.pending()
        self.act(auth, 'approve')
        self.act(auth, 'reject')
        payment.refresh_from_db(); auth.refresh_from_db()
        self.assertEqual((payment.status, auth.status), (PaymentStatus.SUCCESS, ManualPaymentStatus.APPROVED))

    def test_reject_leaves_invoice_untouched(self):
        inv, payment, auth = self.pending()
        self.act(auth, 'reject')
        inv.refresh_from_db(); payment.refresh_from_db()
        self.assertEqual(inv.paid_amount, Decimal('0'))
        self.assertEqual(payment.status, PaymentStatus.FAILED)
        self.act(auth, 'approve')
        inv.refresh_from_db()
        self.assertEqual(inv.paid_amount, Decimal('0'))

    def test_get_changes_nothing(self):
        inv, payment, auth = self.pending()
        self.client.get(reverse('finance:approve_manual_payment', args=[auth.pk]))
        auth.refresh_from_db()
        self.assertEqual(auth.status, ManualPaymentStatus.PENDING)

    def test_chapa_webhook_credits_once(self):
        inv = self.invoice('1000')
        Payment.objects.create(school=self.school, invoice=inv, tx_ref='CHAPA-1', amount_paid=Decimal('1000'),
                               status=PaymentStatus.PENDING)
        ChapaService.process_payment_webhook('CHAPA-1', 'success')
        ChapaService.process_payment_webhook('CHAPA-1', 'success')
        inv.refresh_from_db()
        self.assertEqual((inv.paid_amount, inv.status), (Decimal('1000'), InvoiceStatus.PAID))


class PaymentReminderTests(FinanceBase):
    def setUp(self):
        super().setUp()
        self.overdue = self.invoice('1000', due_in_days=-5, student=self.students[0])
        self.soon = self.invoice('800', paid='300', status=InvoiceStatus.PARTIALLY_PAID, due_in_days=3,
                                 student=self.students[1])
        self.later = self.invoice('500', due_in_days=30, student=self.students[2])
        self.paid = self.invoice('700', paid='700', status=InvoiceStatus.PAID, due_in_days=-5, student=self.students[3])
        self.sms = mock.Mock()
        self.sms.send_sms.return_value = True
        patcher = mock.patch('apps.finance.services_warnings.NotificationService.get_sms_provider', return_value=self.sms)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_metrics(self):
        m = get_fee_warning_metrics(self.school)
        self.assertEqual((m['overdue_count'], m['overdue_amount']), (1, Decimal('1000')))
        self.assertEqual((m['due_soon_count'], m['due_soon_amount']), (1, Decimal('500')))
        self.assertEqual((m['total_unpaid_count'], m['total_unpaid_amount']), (3, Decimal('2000')))

    def test_overdue_reminder_goes_only_to_overdue_with_working_link(self):
        res = send_payment_due_warnings(self.school, 'OVERDUE')
        self.assertEqual((res['total_invoices'], res['sent_sms_count'], res['sent_email_count']), (1, 1, 1))
        phone, text = self.sms.send_sms.call_args.args
        self.assertEqual(phone, self.students[0].phone)
        self.assertIn('OVERDUE', text)
        link = next(w for w in text.split() if '/finance/' in w)
        self.assertEqual(resolve(link).url_name, 'parent_pay')     # the link used to 404
        self.assertEqual(resolve(link).kwargs['invoice_id'], self.overdue.pk)
        self.assertEqual(mail.outbox[0].to, [self.students[0].user.email])

    def test_due_soon_uses_remaining_balance(self):
        send_payment_due_warnings(self.school, 'DUE_SOON')
        text = self.sms.send_sms.call_args.args[1]
        self.assertIn('500.00 ETB', text)
        self.assertIn('REMINDER', text)

    def test_send_view_requires_finance_role(self):
        self.client.force_login(self.teacher)
        self.client.post(reverse('finance:send_payment_warnings'), {'filter_type': 'ALL_UNPAID'})
        self.sms.send_sms.assert_not_called()
        self.client.force_login(self.accountant)
        self.client.post(reverse('finance:send_payment_warnings'), {'filter_type': 'ALL_UNPAID'})
        self.assertEqual(self.sms.send_sms.call_count, 3)
