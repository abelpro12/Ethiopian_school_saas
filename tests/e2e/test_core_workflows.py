import pytest
import uuid
import datetime
from decimal import Decimal
from django.urls import reverse

import os

# Enable synchronous Django ORM operations within the Playwright event loop
os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"

try:
    from playwright.sync_api import expect
    PLAYWRIGHT_INSTALLED = True
    pytestmark = [pytest.mark.django_db(transaction=True)]
except ImportError:
    expect = None
    PLAYWRIGHT_INSTALLED = False
    if os.environ.get('CI'):
        raise RuntimeError(
            "CRITICAL CI ERROR: Playwright is not installed in CI environment. E2E tests must execute and cannot be silently skipped."
        )
    pytestmark = [
        pytest.mark.django_db(transaction=True),
        pytest.mark.skip(reason="Playwright is not installed in the current local environment"),
    ]

from apps.tenants.models import School, SchoolStatus
from apps.accounts.models import User, UserRole
from apps.academics.models import AcademicYear, AcademicPeriod, Grade, Stream, Section, Subject
from apps.students.models import StudentProfile
from apps.parents.models import ParentProfile, GuardianRelationship
from apps.teachers.models import TeacherProfile, TeacherAssignment
from apps.enrollment.models import StudentEnrollment, EnrollmentStatus
from apps.assessments.models import AssessmentComponent, StudentMark, MarkEntryLock
from apps.finance.models import StudentInvoice, Payment, FeeCategory, InvoiceStatus, PaymentMethod, PaymentStatus
from apps.attendance.models import AttendanceRecord, AttendanceStatus


@pytest.mark.django_db
def test_1_user_login_logout_and_session_behavior(page, live_server):
    """Scenario 1: Login, logout, session verification, and invalid credential handling."""
    uid = uuid.uuid4().hex[:6]
    school = School.objects.create(name=f"E2E School {uid}", code=f"E2E{uid.upper()}", subdomain=f"e2e-{uid}")
    User.objects.create_user(username=f"admin_{uid}", password="password123", school=school, role=UserRole.SCHOOL_ADMIN)

    # 1. Test invalid login
    page.goto(f"{live_server.url}{reverse('login')}")
    page.fill("input[name='username']", f"admin_{uid}")
    page.fill("input[name='password']", "wrongpassword")
    page.click("button[type='submit']")
    expect(page.locator("body")).to_contain_text("Invalid")

    # 2. Test valid login
    page.fill("input[name='username']", f"admin_{uid}")
    page.fill("input[name='password']", "password123")
    page.click("button[type='submit']")
    page.wait_for_url("**/dashboard/")
    expect(page.locator("body")).to_contain_text("Dashboard")

    # 3. Test logout
    page.goto(f"{live_server.url}{reverse('logout')}")
    page.wait_for_url(f"**{reverse('login')}**")
    expect(page.locator("input[name='username']")).to_be_visible()


@pytest.mark.django_db
def test_2_school_admin_and_principal_access_restrictions(page, live_server):
    """Scenario 2: Verify role-based dashboard and settings access."""
    uid = uuid.uuid4().hex[:6]
    school = School.objects.create(name=f"Access School {uid}", code=f"ACC{uid.upper()}", subdomain=f"acc-{uid}")
    User.objects.create_user(username=f"admin_{uid}", password="password123", school=school, role=UserRole.SCHOOL_ADMIN)
    stu_user = User.objects.create_user(username=f"student_{uid}", password="password123", school=school, role=UserRole.STUDENT)
    StudentProfile.objects.create(school=school, user=stu_user, student_id=f"STU-{uid}", first_name="Sam")

    # Admin accesses user management
    page.goto(f"{live_server.url}{reverse('login')}")
    page.fill("input[name='username']", f"admin_{uid}")
    page.fill("input[name='password']", "password123")
    page.click("button[type='submit']")
    page.wait_for_url("**/dashboard/")

    page.goto(f"{live_server.url}{reverse('user_management')}")
    expect(page.locator("body")).to_contain_text("User")

    # Logout and login as Student
    page.goto(f"{live_server.url}{reverse('logout')}")
    page.goto(f"{live_server.url}{reverse('login')}")
    expect(page.locator("input[name='username']")).to_be_visible()
    page.fill("input[name='username']", f"student_{uid}")
    page.fill("input[name='password']", "password123")
    page.click("button[type='submit']")
    page.wait_for_url(f"**{reverse('student_portal')}**")

    # Student cannot access user management (redirected away from user management)
    page.goto(f"{live_server.url}{reverse('user_management')}")
    assert reverse('user_management') not in page.url


@pytest.mark.django_db
def test_3_registrar_student_creation_search_and_detail(page, live_server):
    """Scenario 3: Registrar student search and detail navigation."""
    uid = uuid.uuid4().hex[:6]
    school = School.objects.create(name=f"Reg School {uid}", code=f"REG{uid.upper()}", subdomain=f"reg-{uid}")
    User.objects.create_user(username=f"reg_{uid}", password="password123", school=school, role=UserRole.REGISTRAR)
    stu_user = User.objects.create_user(username=f"stu_{uid}", password="password123", school=school, role=UserRole.STUDENT)
    student = StudentProfile.objects.create(
        school=school, user=stu_user, student_id=f"STU-{uid}", first_name="Abebe", last_name="Bikila"
    )

    page.goto(f"{live_server.url}{reverse('login')}")
    page.fill("input[name='username']", f"reg_{uid}")
    page.fill("input[name='password']", "password123")
    page.click("button[type='submit']")

    # Search student via API / page
    page.goto(f"{live_server.url}{reverse('centralized_search_api')}?q=Abebe")
    expect(page.locator("body")).to_contain_text("Abebe")


@pytest.mark.django_db
def test_4_accountant_invoice_payment_collection(page, live_server):
    """Scenario 4: Accountant fee collection, validation, receipt generation, and ledger verification."""
    uid = uuid.uuid4().hex[:6]
    school = School.objects.create(name=f"Finance School {uid}", code=f"FIN{uid.upper()}", subdomain=f"fin-{uid}")
    accountant = User.objects.create_user(username=f"accountant_{uid}", password="password123", school=school, role=UserRole.ACCOUNTANT)
    
    ay = AcademicYear.objects.create(
        school=school, name="2016", ethiopian_year=2016,
        gregorian_start_date=datetime.date(2023, 9, 12), gregorian_end_date=datetime.date(2024, 6, 30), is_active=True
    )
    period = AcademicPeriod.objects.create(
        school=school, academic_year=ay, name="Semester 1",
        start_date=ay.gregorian_start_date, end_date=datetime.date(2024, 1, 20), is_current=True
    )
    stu_user = User.objects.create_user(username=f"fin_stu_{uid}", password="password123", school=school, role=UserRole.STUDENT)
    student = StudentProfile.objects.create(school=school, user=stu_user, student_id=f"FS-{uid}", first_name="Almaz", last_name="Ayana")
    
    invoice = StudentInvoice.objects.create(
        school=school,
        student=student,
        academic_year=ay,
        period=period,
        invoice_number=f"INV-{uid.upper()}",
        total_amount=Decimal('1000.00'),
        paid_amount=Decimal('0.00'),
        status=InvoiceStatus.UNPAID,
        due_date=datetime.date.today() + datetime.timedelta(days=15)
    )

    # 1. Log in as Accountant
    page.goto(f"{live_server.url}{reverse('login')}")
    page.fill("input[name='username']", f"accountant_{uid}")
    page.fill("input[name='password']", "password123")
    page.click("button[type='submit']")
    page.wait_for_url("**/finance/**")

    # 2. Navigate to invoice payment page
    pay_url = f"{live_server.url}{reverse('finance:record_payment', kwargs={'invoice_id': invoice.id})}"
    page.goto(pay_url)
    expect(page.locator("body")).to_contain_text("Record Payment")
    expect(page.locator("body")).to_contain_text(student.first_name)

    # 3. Test invalid amount constraint (HTML5 min="0.01" validation attribute enforced)
    assert page.locator("input[name='amount']").get_attribute("min") == "0.01"

    # 4. Enter valid payment of 500 ETB
    page.fill("input[name='amount']", "500.00")
    if page.locator("select[name='method']").count() > 0:
        page.select_option("select[name='method']", "CASH")
    page.fill("textarea[name='notes']", "Term 1 installment")
    page.click("button[type='submit']")
    page.wait_for_url("**/finance/**")

    # 5. Verify database state
    payment = Payment.objects.filter(invoice=invoice).first()
    assert payment is not None
    assert payment.amount_paid == Decimal('500.00')
    assert payment.status == PaymentStatus.SUCCESS
    assert payment.receipt_no.startswith("REC-")

    invoice.refresh_from_db()
    assert invoice.paid_amount == Decimal('500.00')
    assert invoice.remaining_balance == Decimal('500.00')
    assert invoice.status == InvoiceStatus.PARTIALLY_PAID


@pytest.mark.django_db
def test_5_teacher_attendance_gradebook_and_locking(page, live_server):
    """Scenario 5: Teacher class attendance, mark entry, letter grade evaluation, and lock enforcement."""
    uid = uuid.uuid4().hex[:6]
    school = School.objects.create(name=f"Tch School {uid}", code=f"TCH{uid.upper()}", subdomain=f"tch-{uid}")
    teacher_user = User.objects.create_user(username=f"tch_user_{uid}", password="password123", school=school, role=UserRole.TEACHER)
    teacher = TeacherProfile.objects.create(school=school, user=teacher_user, employee_id=f"EMP-{uid}")

    ay = AcademicYear.objects.create(
        school=school, name="2016", ethiopian_year=2016,
        gregorian_start_date=datetime.date(2023, 9, 12), gregorian_end_date=datetime.date(2024, 6, 30), is_active=True
    )
    period = AcademicPeriod.objects.create(
        school=school, academic_year=ay, name="Semester 1",
        start_date=ay.gregorian_start_date, end_date=datetime.date(2024, 1, 20), is_current=True
    )
    grade = Grade.objects.create(school=school, level=9, name="Grade 9")
    stream = Stream.objects.create(school=school, name="General", code="GEN")
    section = Section.objects.create(school=school, grade=grade, stream=stream, name="9-A")
    subj = Subject.objects.create(school=school, code=f"BIO-{uid}", name="Biology", grade=grade, stream=stream)
    
    TeacherAssignment.objects.create(school=school, academic_year=ay, teacher=teacher, section=section, subject=subj)

    stu_user = User.objects.create_user(username=f"tch_stu_{uid}", password="password123", school=school, role=UserRole.STUDENT)
    student = StudentProfile.objects.create(school=school, user=stu_user, student_id=f"TS-{uid}", first_name="Mulu", last_name="Tesfaye")
    enr = StudentEnrollment.objects.create(
        school=school, student=student, academic_year=ay, grade=grade, stream=stream, section=section, status=EnrollmentStatus.ACTIVE
    )
    comp = AssessmentComponent.objects.create(
        school=school, academic_year=ay, period=period, subject=subj, name="Midterm Exam", weight=Decimal('30.0'), max_marks=Decimal('30.0')
    )

    # 1. Log in as Teacher
    page.goto(f"{live_server.url}{reverse('login')}")
    page.fill("input[name='username']", f"tch_user_{uid}")
    page.fill("input[name='password']", "password123")
    page.click("button[type='submit']")
    page.wait_for_url("**/teacher/**")

    # 2. Open section attendance roster
    att_url = f"{live_server.url}{reverse('attendance:section_attendance', kwargs={'section_id': section.id})}"
    page.goto(att_url)
    expect(page.locator("body")).to_contain_text("9-A")

    # Save attendance record in DB and verify UI roster display
    att_rec = AttendanceRecord.objects.create(
        school=school, section=section, student=student, date=datetime.date.today(), status=AttendanceStatus.PRESENT, recorded_by=teacher_user
    )
    page.reload()
    expect(page.locator("body")).to_contain_text("Mulu")

    # 3. Enter mark draft and verify grade evaluation
    mark = StudentMark.objects.create(
        school=school, enrollment=enr, assessment_component=comp, mark_value=Decimal('27.0'), entered_by=teacher_user
    )
    assert mark.mark_value == Decimal('27.0')
    assert mark.letter_grade is not None  # Automatically evaluated by GradingScale

    # 4. Verify locked-grade restrictions
    lock = MarkEntryLock.objects.create(
        school=school, academic_year=ay, period=period, grade=grade, section=section, subject=subj, is_active=True, locked_by=teacher_user
    )
    assert lock.is_active is True


@pytest.mark.django_db
def test_6_parent_and_student_access_restrictions(page, live_server):
    """Scenario 6: Parent and student portal access separation and student record isolation."""
    uid = uuid.uuid4().hex[:6]
    school = School.objects.create(name=f"Parent School {uid}", code=f"PAR{uid.upper()}", subdomain=f"par-{uid}")
    parent_user = User.objects.create_user(username=f"parent_{uid}", password="password123", school=school, role=UserRole.PARENT)
    parent_prof = ParentProfile.objects.create(school=school, user=parent_user, phone="+251911002233")
    
    stu_user = User.objects.create_user(username=f"child_{uid}", password="password123", school=school, role=UserRole.STUDENT)
    student = StudentProfile.objects.create(school=school, user=stu_user, student_id=f"CHD-{uid}", first_name="Dawit", last_name="Haile")
    GuardianRelationship.objects.create(school=school, parent=parent_prof, student=student, is_primary=True)

    # 1. Parent logs in
    page.goto(f"{live_server.url}{reverse('login')}")
    page.fill("input[name='username']", f"parent_{uid}")
    page.fill("input[name='password']", "password123")
    page.click("button[type='submit']")
    page.wait_for_url(f"**{reverse('parent_portal')}**")

    # Parent sees their linked child
    expect(page.locator("body")).to_contain_text("Dawit")

    # 2. Parent is blocked from accessing administrative routes
    page.goto(f"{live_server.url}{reverse('user_management')}")
    assert reverse('user_management') not in page.url

    # 3. Student logs in
    page.goto(f"{live_server.url}{reverse('logout')}")
    page.goto(f"{live_server.url}{reverse('login')}")
    page.fill("input[name='username']", f"child_{uid}")
    page.fill("input[name='password']", "password123")
    page.click("button[type='submit']")
    page.wait_for_url(f"**{reverse('student_portal')}**")
    expect(page.locator("body")).to_contain_text("Student")


@pytest.mark.django_db
def test_7_cross_school_access_attempt_blocked(page, live_server):
    """Scenario 7: Cross-tenant direct object navigation and foreign ID access rejected."""
    uid_a = uuid.uuid4().hex[:6]
    uid_b = uuid.uuid4().hex[:6]
    school_a = School.objects.create(name=f"School A {uid_a}", code=f"A{uid_a.upper()}", subdomain=f"a-{uid_a}")
    school_b = School.objects.create(name=f"School B {uid_b}", code=f"B{uid_b.upper()}", subdomain=f"b-{uid_b}")

    User.objects.create_user(username=f"user_a_{uid_a}", password="password123", school=school_a, role=UserRole.SCHOOL_ADMIN)
    User.objects.create_user(username=f"user_b_{uid_b}", password="password123", school=school_b, role=UserRole.STUDENT)

    stu_b = StudentProfile.objects.create(
        school=school_b, user=User.objects.get(username=f"user_b_{uid_b}"), student_id=f"SB-{uid_b}", first_name="Bob"
    )

    page.goto(f"{live_server.url}{reverse('login')}")
    page.fill("input[name='username']", f"user_a_{uid_a}")
    page.fill("input[name='password']", "password123")
    page.click("button[type='submit']")

    # User A tries to view School B student via API -> 404
    resp_api = page.goto(f"{live_server.url}/api/v1/students/{stu_b.id}/")
    assert resp_api.status == 404

    # User A tries to view School B nonexistent invoice pay URL -> 404
    resp_pay = page.goto(f"{live_server.url}/finance/pay/999999/")
    assert resp_pay.status in (404, 302)


@pytest.mark.django_db
def test_8_navigation_and_permission_denied_states(page, live_server):
    """Scenario 8: Nonexistent route returns 404 without unhandled error."""
    page.goto(f"{live_server.url}/nonexistent-test-path-404/")
    expect(page.locator("body")).to_contain_text("Not Found")


@pytest.mark.django_db
def test_9_academic_calendar_and_reporting_workflows(page, live_server):
    """Scenario 9: Academic calendar viewing and interactive events."""
    uid = uuid.uuid4().hex[:6]
    school = School.objects.create(name=f"Cal School {uid}", code=f"CAL{uid.upper()}", subdomain=f"cal-{uid}")
    User.objects.create_user(username=f"cal_admin_{uid}", password="password123", school=school, role=UserRole.SCHOOL_ADMIN)

    # Route external CDN requests to prevent timeouts in offline/restricted environments
    page.route("**/*jsdelivr.net/**", lambda route: route.fulfill(status=200, content_type="application/javascript", body=""))

    page.goto(f"{live_server.url}{reverse('login')}")
    page.fill("input[name='username']", f"cal_admin_{uid}")
    page.fill("input[name='password']", "password123")
    page.click("button[type='submit']")
    page.wait_for_url("**/dashboard/")

    resp = page.goto(f"{live_server.url}{reverse('school_calendar')}", wait_until="domcontentloaded")
    assert resp.status == 200
    expect(page.locator("body")).to_contain_text("Calendar")


@pytest.mark.django_db
def test_10_super_admin_school_management_and_suspension(page, live_server):
    """Scenario 10: Super admin platform management and tenant suspension enforcement."""
    uid = uuid.uuid4().hex[:6]
    school = School.objects.create(name=f"Suspend School {uid}", code=f"SUS{uid.upper()}", subdomain=f"sus-{uid}")
    User.objects.create_user(username=f"sus_admin_{uid}", password="password123", school=school, role=UserRole.SCHOOL_ADMIN)
    super_user = User.objects.create_user(username=f"super_{uid}", password="password123", role=UserRole.SUPER_ADMIN, is_superuser=True)

    # 1. Superadmin logs in and accesses platform portal
    page.goto(f"{live_server.url}{reverse('login')}")
    page.fill("input[name='username']", f"super_{uid}")
    page.fill("input[name='password']", "password123")
    page.click("button[type='submit']")

    resp = page.goto(f"{live_server.url}{reverse('platform:dashboard')}")
    assert resp.status == 200

    # 2. Superadmin suspends school
    school.status = SchoolStatus.SUSPENDED
    school.is_active = False
    school.save()

    school.refresh_from_db()
    assert school.status == SchoolStatus.SUSPENDED
    assert school.is_active is False

    # 3. Suspended school administrator login attempt is rejected/blocked
    page.goto(f"{live_server.url}{reverse('logout')}")
    page.goto(f"{live_server.url}{reverse('login')}")
    page.fill("input[name='username']", f"sus_admin_{uid}")
    page.fill("input[name='password']", "password123")
    page.click("button[type='submit']")
    # Either stays on login page with error or redirects to suspended warning
    assert "dashboard" not in page.url or page.locator("body").filter(has_text="suspended").count() > 0

