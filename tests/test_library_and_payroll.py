"""Library lending and payroll calculation through the real pages."""
import datetime
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User, UserRole
from apps.attendance.models import StaffAttendanceRecord, StaffAttendanceStatus
from apps.hr.models import (AllowanceDeduction, ItemType, LateDeductionPolicy, PayrollPeriod, Payslip,
                            PayslipStatus, SalaryStructure)
from apps.library.models import Book, BookCopy, BookStatus, BorrowRecord
from apps.students.models import StudentProfile
from apps.tenants.models import School, SchoolStatus


def make_user(school, username, role):
    return User.objects.create_user(username=username, password='x', school=school, role=role,
                                    must_change_password=False, first_name=username.title())


class LibraryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name='Lib School', code='LIB', subdomain='lib', status=SchoolStatus.ACTIVE)
        cls.other_school = School.objects.create(name='Other', code='OTL', subdomain='otl', status=SchoolStatus.ACTIVE)
        cls.librarian = make_user(cls.school, 'librarian', UserRole.LIBRARIAN)
        stu_user = make_user(cls.school, 'reader', UserRole.STUDENT)
        cls.student = StudentProfile.objects.create(school=cls.school, user=stu_user, student_id='LIB-1', first_name='Reader')

    def setUp(self):
        self.client.force_login(self.librarian)

    def add_book(self, copies=2, **extra):
        data = {'title': 'Physics 9', 'author': 'MoE', 'category': 'TEXTBOOK', 'total_copies': str(copies)}
        data.update(extra)
        return self.client.post(reverse('library:add_book'), data)

    def test_add_book_creates_copies(self):
        self.add_book(copies=3)
        book = Book.objects.get(school=self.school, title='Physics 9')
        self.assertEqual(book.copies.count(), 3)
        self.assertTrue(all(c.status == BookStatus.AVAILABLE for c in book.copies.all()))

    def test_add_and_issue_to_student(self):
        self.add_book(issue_immediately='on', student_id=self.student.pk)
        loan = BorrowRecord.objects.get(school=self.school)
        self.assertEqual(loan.borrower_student, self.student)
        self.assertEqual(loan.book_copy.status, BookStatus.BORROWED)
        self.assertEqual(loan.due_date, datetime.date.today() + datetime.timedelta(days=14))

    def test_add_and_issue_to_outside_borrower(self):
        # Used to crash (a staff profile stored where a user is expected) and leave a half-saved book.
        resp = self.add_book(issue_immediately='on', external_borrower_name='Ato Kebede')
        self.assertRedirects(resp, reverse('library:dashboard'), fetch_redirect_response=False)
        loan = BorrowRecord.objects.get(school=self.school)
        self.assertIsNone(loan.borrower_staff)
        self.assertIn('Ato Kebede', loan.notes)
        self.assertEqual(loan.book_copy.status, BookStatus.BORROWED)

    def test_issue_and_return(self):
        self.add_book(copies=1)
        book = Book.objects.get(school=self.school)
        due = (datetime.date.today() + datetime.timedelta(days=7)).isoformat()
        self.client.post(reverse('library:dashboard'), {'action': 'issue_book', 'book_id': book.pk,
                                                        'student_id': self.student.pk, 'due_date': due})
        loan = BorrowRecord.objects.get()
        self.assertEqual(loan.book_copy.status, BookStatus.BORROWED)

        # No copies left
        resp = self.client.post(reverse('library:dashboard'), {'action': 'issue_book', 'book_id': book.pk,
                                                               'student_id': self.student.pk, 'due_date': due}, follow=True)
        self.assertContains(resp, 'No available copies')
        self.assertEqual(BorrowRecord.objects.count(), 1)

        self.client.post(reverse('library:dashboard'), {'action': 'return_book', 'record_id': loan.pk})
        loan.refresh_from_db()
        self.assertEqual(loan.return_date, datetime.date.today())
        self.assertEqual(loan.returned_to, self.librarian)
        self.assertEqual(loan.book_copy.status, BookStatus.AVAILABLE)

    def test_overdue_listed_on_dashboard(self):
        book = Book.objects.create(school=self.school, title='Late Book')
        copy = BookCopy.objects.create(school=self.school, book=book, copy_number='COPY-001', status=BookStatus.BORROWED)
        BorrowRecord.objects.create(school=self.school, book_copy=copy, borrower_student=self.student,
                                    due_date=datetime.date.today() - datetime.timedelta(days=3))
        resp = self.client.get(reverse('library:dashboard'))
        self.assertEqual(resp.context['overdue_count'], 1)

    def test_cannot_delete_book_on_loan_and_get_does_nothing(self):
        self.add_book(copies=1, issue_immediately='on', student_id=self.student.pk)
        book = Book.objects.get(school=self.school)
        self.client.get(reverse('library:delete_book', args=[book.pk]))
        self.client.post(reverse('library:delete_book', args=[book.pk]))
        self.assertTrue(Book.objects.filter(pk=book.pk).exists())
        BorrowRecord.objects.update(return_date=datetime.date.today())
        self.client.post(reverse('library:delete_book', args=[book.pk]))
        self.assertFalse(Book.objects.filter(pk=book.pk).exists())

    def test_other_schools_loans_untouchable(self):
        book = Book.objects.create(school=self.other_school, title='Theirs')
        copy = BookCopy.objects.create(school=self.other_school, book=book, copy_number='C1', status=BookStatus.BORROWED)
        loan = BorrowRecord.objects.create(school=self.other_school, book_copy=copy, due_date=datetime.date.today())
        self.client.post(reverse('library:dashboard'), {'action': 'return_book', 'record_id': loan.pk})
        loan.refresh_from_db()
        self.assertIsNone(loan.return_date)

    def test_students_cannot_manage_library(self):
        self.client.force_login(self.student.user)
        self.add_book()
        self.assertFalse(Book.objects.exists())


class PayrollTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name='Pay School', code='PAY', subdomain='pay', status=SchoolStatus.ACTIVE)
        cls.hr = make_user(cls.school, 'hrmanager', UserRole.HR_MANAGER)
        cls.teacher = make_user(cls.school, 'teacher1', UserRole.TEACHER)
        cls.librarian = make_user(cls.school, 'librarian1', UserRole.LIBRARIAN)
        cls.no_salary = make_user(cls.school, 'newhire', UserRole.TEACHER)
        cls.student = make_user(cls.school, 'pupil', UserRole.STUDENT)
        cls.start = datetime.date(2026, 3, 2)

    def setUp(self):
        self.client.force_login(self.hr)
        self.period = PayrollPeriod.objects.create(
            school=self.school, name='Megabit', start_date=self.start, end_date=self.start + datetime.timedelta(days=27),
            working_days=20, deduct_absences=True, late_deduction_policy=LateDeductionPolicy.GRACE_3)
        self.salary = SalaryStructure.objects.create(school=self.school, staff_user=self.teacher, basic_salary=Decimal('10000'))
        SalaryStructure.objects.create(school=self.school, staff_user=self.librarian, basic_salary=Decimal('6000'))

    def attend(self, user, status, count, offset=0):
        for i in range(count):
            StaffAttendanceRecord.objects.create(school=self.school, staff_user=user, status=status,
                                                 date=self.start + datetime.timedelta(days=offset + i))

    def process(self):
        return self.client.post(reverse('hr:process_payroll', args=[self.period.pk]), follow=True)

    def slip(self, user):
        return Payslip.objects.get(payroll_period=self.period, staff_user=user)

    def test_deductions_allowances_and_net(self):
        self.attend(self.teacher, StaffAttendanceStatus.ABSENT, 2)
        self.attend(self.teacher, StaffAttendanceStatus.HALF_DAY, 1, offset=2)
        self.attend(self.teacher, StaffAttendanceStatus.LATE, 3, offset=3)    # grace: 3 lates = 0.5 day
        AllowanceDeduction.objects.create(school=self.school, salary_structure=self.salary, type=ItemType.ALLOWANCE,
                                          title='Transport', amount=Decimal('500'))
        AllowanceDeduction.objects.create(school=self.school, salary_structure=self.salary, type=ItemType.DEDUCTION,
                                          title='Pension 7%', amount=Decimal('7'), is_percentage=True)
        self.process()
        s = self.slip(self.teacher)
        # daily 500; absence 2.5 days = 1250; late 0.5 day = 250; pension 700
        self.assertEqual(s.daily_rate, Decimal('500.00'))
        self.assertEqual(s.absent_days, Decimal('2.5'))
        self.assertEqual(s.attendance_deduction_total, Decimal('1500.00'))
        self.assertEqual(s.total_allowances, Decimal('500.00'))
        self.assertEqual(s.total_deductions, Decimal('2200.00'))
        self.assertEqual(s.net_salary, Decimal('8300.00'))
        self.assertEqual(s.status, PayslipStatus.GENERATED)

    def test_librarians_are_on_payroll(self):
        self.process()
        self.assertEqual(self.slip(self.librarian).net_salary, Decimal('6000.00'))

    def test_no_invented_salary_for_staff_without_one(self):
        resp = self.process()
        self.assertFalse(Payslip.objects.filter(staff_user=self.no_salary).exists())
        self.assertFalse(SalaryStructure.objects.filter(staff_user=self.no_salary).exists())
        self.assertContains(resp, 'without a salary set up')
        self.assertFalse(Payslip.objects.filter(staff_user=self.student).exists())

    def test_reprocessing_is_idempotent_and_keeps_paid_slips(self):
        self.process()
        teacher_slip = self.slip(self.teacher)
        items_before = teacher_slip.items.count()
        Payslip.objects.filter(pk=self.slip(self.librarian).pk).update(status=PayslipStatus.PAID, net_salary=Decimal('1'))
        self.attend(self.teacher, StaffAttendanceStatus.ABSENT, 1)
        self.process()
        self.assertEqual(Payslip.objects.filter(payroll_period=self.period, staff_user=self.teacher).count(), 1)
        self.assertEqual(self.slip(self.teacher).net_salary, Decimal('9500.00'))
        self.assertEqual(self.slip(self.teacher).items.count(), items_before + 1)
        paid = self.slip(self.librarian)
        self.assertEqual((paid.status, paid.net_salary), (PayslipStatus.PAID, Decimal('1.00')))

    def test_net_salary_never_negative(self):
        self.attend(self.teacher, StaffAttendanceStatus.ABSENT, 25)
        self.process()
        self.assertEqual(self.slip(self.teacher).net_salary, Decimal('0.00'))

    def test_only_hr_can_process(self):
        self.client.force_login(self.teacher)
        self.client.post(reverse('hr:process_payroll', args=[self.period.pk]))
        self.assertFalse(Payslip.objects.exists())
