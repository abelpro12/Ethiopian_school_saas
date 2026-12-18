import os
import uuid
import datetime
from decimal import Decimal
import pytest

from django.test import Client, TestCase
from django.db import transaction, IntegrityError
from django.db.models import F, Count
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError

from apps.schools.models import School
from apps.accounts.models import User
from apps.academics.models import (
    AcademicYear, AcademicPeriod, Grade, Section, Subject, Stream,
    PeriodSlot, TimetableSlot, DayOfWeek
)
from apps.students.models import StudentProfile
from apps.enrollment.models import StudentEnrollment, EnrollmentStatus
from apps.teachers.models import TeacherProfile, TeacherAssignment
from apps.attendance.models import AttendanceRecord, AttendanceStatus
from apps.assessments.models import AssessmentComponent, StudentMark, MarkStatus
from apps.finance.models import FeeCategory, StudentInvoice, Payment, InvoiceStatus, PaymentStatus
from apps.library.models import Book, BookCopy, BorrowRecord, BookStatus
from apps.parents.models import ParentProfile, GuardianRelationship
from apps.communication.models import SMSTemplate, SMSTemplateType
from utils.file_security import validate_file_upload


class FinalComprehensiveFunctionalAcceptanceTests(TestCase):
    """
    Final Comprehensive Functional & Application Testing, Defect Discovery,
    Remediation and Acceptance Test Suite.
    """

    def setUp(self):
        # Create 3 isolated test schools
        self.school_a = School.objects.create(name="School A - QA Academy", code=f"QA_A_{uuid.uuid4().hex[:4]}", subdomain=f"qaa_{uuid.uuid4().hex[:4]}", status="ACTIVE")
        self.school_b = School.objects.create(name="School B - QA Academy", code=f"QA_B_{uuid.uuid4().hex[:4]}", subdomain=f"qab_{uuid.uuid4().hex[:4]}", status="ACTIVE")
        self.school_c = School.objects.create(name="School C - QA Academy", code=f"QA_C_{uuid.uuid4().hex[:4]}", subdomain=f"qac_{uuid.uuid4().hex[:4]}", status="ACTIVE")

        # Academic structure for School A
        self.ay_a = AcademicYear.objects.create(
            school=self.school_a,
            name="2026/27",
            ethiopian_year=2019,
            gregorian_start_date=datetime.date(2026, 9, 11),
            gregorian_end_date=datetime.date(2027, 6, 30),
            is_active=True
        )
        self.period_a = AcademicPeriod.objects.create(
            school=self.school_a,
            academic_year=self.ay_a,
            name="Semester 1",
            start_date=self.ay_a.gregorian_start_date,
            end_date=datetime.date(2027, 1, 31),
            is_current=True
        )
        self.grade_11 = Grade.objects.create(school=self.school_a, name="Grade 11", level=11)
        self.stream_nat = Stream.objects.create(school=self.school_a, name="Natural Science", code="NAT")
        self.section_11a = Section.objects.create(school=self.school_a, grade=self.grade_11, stream=self.stream_nat, name="11-A", capacity=40)

        # Users
        self.admin_a = User.objects.create_user(username=f"admin_qa_{uuid.uuid4().hex[:6]}", password="AdminPassword123!", school=self.school_a, role='SCHOOL_ADMIN')
        self.stu_user_a = User.objects.create_user(username=f"stu_qa_{uuid.uuid4().hex[:6]}", password="StuPassword123!", school=self.school_a, role='STUDENT')
        self.student_a = StudentProfile.objects.create(
            user=self.stu_user_a,
            school=self.school_a,
            student_id="QA-STU-001",
            admission_number="ADM-QA-001",
            first_name="Helen",
            middle_name="Tesfaye",
            last_name="Girma",
            gender="F",
            date_of_birth=datetime.date(2009, 8, 20)
        )
        self.enrollment_a = StudentEnrollment.objects.create(
            school=self.school_a,
            student=self.student_a,
            academic_year=self.ay_a,
            grade=self.grade_11,
            stream=self.stream_nat,
            section=self.section_11a,
            status=EnrollmentStatus.ACTIVE
        )

    def test_01_authentication_lifecycle(self):
        client = Client()
        # Valid login
        res = client.post('/login/', {'username': self.admin_a.username, 'password': 'AdminPassword123!'})
        self.assertEqual(res.status_code, 302)
        self.assertIn('/dashboard', res.get('Location'))

        # Invalid password
        bad_res = client.post('/login/', {'username': self.admin_a.username, 'password': 'WrongPassword!'})
        self.assertEqual(bad_res.status_code, 200)

        # Logout and session invalidation
        client.get('/logout/')
        res_post_logout = client.get('/dashboard/')
        self.assertIn(res_post_logout.status_code, [302, 401, 403])

    def test_02_multi_tenant_isolation_and_idor(self):
        # Create student in School B
        user_b = User.objects.create_user(username=f"stu_b_{uuid.uuid4().hex[:6]}", password="Pass123!", school=self.school_b, role='STUDENT')
        student_b = StudentProfile.objects.create(
            user=user_b, school=self.school_b, student_id="B-001", admission_number="ADM-B-001",
            first_name="Biruk", middle_name="Mulugeta", last_name="Hailu", gender="M", date_of_birth=datetime.date(2010, 2, 2)
        )

        client = Client()
        client.post('/login/', {'username': self.admin_a.username, 'password': 'AdminPassword123!'})
        res = client.get(f'/students/{student_b.id}/')
        self.assertIn(res.status_code, [403, 404, 302])

        # ORM Scoping
        overlap = set(StudentProfile.objects.filter(school=self.school_a).values_list('id', flat=True)).intersection(
            set(StudentProfile.objects.filter(school=self.school_b).values_list('id', flat=True))
        )
        self.assertEqual(len(overlap), 0)

    def test_03_duplicate_admission_number_rejection(self):
        user_dup = User.objects.create_user(username=f"dup_{uuid.uuid4().hex[:6]}", password="Pass123!", school=self.school_a, role='STUDENT')
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                StudentProfile.objects.create(
                    user=user_dup,
                    school=self.school_a,
                    student_id="QA-STU-001",  # duplicate student_id in same school!
                    admission_number="ADM-QA-002",
                    first_name="Dup", middle_name="User", last_name="Test", gender="M", date_of_birth=datetime.date(2010, 1, 1)
                )

    def test_04_attendance_uniqueness_and_percentage(self):
        att_date = datetime.date(2026, 11, 2)
        att1 = AttendanceRecord.objects.create(
            school=self.school_a, section=self.section_11a, student=self.student_a, date=att_date, status=AttendanceStatus.PRESENT
        )
        # Duplicate attendance on same date blocked
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AttendanceRecord.objects.create(
                    school=self.school_a, section=self.section_11a, student=self.student_a, date=att_date, status=AttendanceStatus.ABSENT
                )

        # 4 more days: 3 present, 1 absent -> Total 5 days (4 present, 1 absent = 80%)
        dates = [datetime.date(2026, 11, d) for d in [3, 4, 5, 6]]
        statuses = [AttendanceStatus.PRESENT, AttendanceStatus.PRESENT, AttendanceStatus.PRESENT, AttendanceStatus.ABSENT]
        for d, st in zip(dates, statuses):
            AttendanceRecord.objects.create(school=self.school_a, section=self.section_11a, student=self.student_a, date=d, status=st)

        total = AttendanceRecord.objects.filter(school=self.school_a, student=self.student_a).count()
        present = AttendanceRecord.objects.filter(school=self.school_a, student=self.student_a, status=AttendanceStatus.PRESENT).count()
        self.assertEqual(total, 5)
        self.assertEqual(present, 4)
        pct = (present / total) * 100
        self.assertEqual(pct, 80.0)

    def test_05_timetable_conflict_detection(self):
        t_user = User.objects.create_user(username=f"t_{uuid.uuid4().hex[:6]}", password="Pass123!", school=self.school_a, role='TEACHER')
        teacher = TeacherProfile.objects.create(user=t_user, school=self.school_a, employee_id="EMP-T1", department="Math", gender="M")
        subject = Subject.objects.create(school=self.school_a, code="MATH11", name="Math 11", grade=self.grade_11, stream=self.stream_nat)
        p_slot = PeriodSlot.objects.create(school=self.school_a, name="P1", start_time=datetime.time(8, 30), end_time=datetime.time(9, 15))

        # Initial slot
        slot1 = TimetableSlot.objects.create(
            school=self.school_a, academic_year=self.ay_a, section=self.section_11a, subject=subject, teacher=teacher,
            day_of_week=DayOfWeek.MONDAY, period_slot=p_slot, room="R101"
        )

        # Conflict 1: Duplicate section slot on same period (DB constraint)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TimetableSlot.objects.create(
                    school=self.school_a, academic_year=self.ay_a, section=self.section_11a, subject=subject,
                    day_of_week=DayOfWeek.MONDAY, period_slot=p_slot, room="R102"
                )

        # Conflict 2: Teacher conflict in different section
        section_11b = Section.objects.create(school=self.school_a, grade=self.grade_11, stream=self.stream_nat, name="11-B", capacity=40)
        with self.assertRaises(ValidationError):
            slot2 = TimetableSlot(
                school=self.school_a, academic_year=self.ay_a, section=section_11b, subject=subject, teacher=teacher,
                day_of_week=DayOfWeek.MONDAY, period_slot=p_slot, room="R103"
            )
            slot2.save()

        # Conflict 3: Room conflict in different section
        with self.assertRaises(ValidationError):
            slot3 = TimetableSlot(
                school=self.school_a, academic_year=self.ay_a, section=section_11b, subject=subject, teacher=None,
                day_of_week=DayOfWeek.MONDAY, period_slot=p_slot, room="R101"  # R101 already booked
            )
            slot3.save()

    def test_06_finance_atomic_increment_and_idempotency(self):
        inv = StudentInvoice.objects.create(
            school=self.school_a, student=self.student_a, academic_year=self.ay_a,
            invoice_number=f"INV-QA-{uuid.uuid4().hex[:6]}", total_amount=Decimal('5000.00'),
            paid_amount=Decimal('0.00'), status=InvoiceStatus.UNPAID, due_date=datetime.date(2026, 12, 31)
        )

        # Atomic increment
        StudentInvoice.objects.filter(id=inv.id).update(paid_amount=F('paid_amount') + Decimal('1500.00'))
        inv.refresh_from_db()
        self.assertEqual(inv.paid_amount, Decimal('1500.00'))
        self.assertEqual(inv.total_amount - inv.paid_amount, Decimal('3500.00'))

        # Idempotent payment
        tx = f"TX-IDEMP-{uuid.uuid4().hex[:6]}"
        p1 = Payment.objects.create(school=self.school_a, invoice=inv, amount_paid=Decimal('1500.00'), payment_method="CHAPA", tx_ref=tx, status=PaymentStatus.SUCCESS)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Payment.objects.create(school=self.school_a, invoice=inv, amount_paid=Decimal('1500.00'), payment_method="CHAPA", tx_ref=tx, status=PaymentStatus.SUCCESS)

    def test_07_library_borrow_inventory_deduction(self):
        book = Book.objects.create(school=self.school_a, title="Chemistry Grade 11", isbn=f"978-QA-{uuid.uuid4().hex[:4]}", total_copies=2)
        c1 = BookCopy.objects.create(school=self.school_a, book=book, copy_number="C1", status=BookStatus.AVAILABLE)
        c2 = BookCopy.objects.create(school=self.school_a, book=book, copy_number="C2", status=BookStatus.AVAILABLE)

        self.assertEqual(book.available_copies, 2)
        borrow = BorrowRecord.objects.create(school=self.school_a, book_copy=c1, borrower_student=self.student_a, due_date=datetime.date.today() + datetime.timedelta(days=7))
        c1.status = BookStatus.BORROWED
        c1.save()
        self.assertEqual(book.available_copies, 1)

    def test_08_file_upload_security(self):
        fake_png = SimpleUploadedFile("danger.png", b"MZ\x90\x00 (Fake PE binary)", content_type="image/png")
        with self.assertRaises(ValidationError):
            validate_file_upload(fake_png)
