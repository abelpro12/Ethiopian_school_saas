import pytest
import datetime
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.tenants.models import School
from apps.accounts.models import User, UserRole
from apps.academics.models import Grade, Stream, Section, AcademicYear, AcademicPeriod, Subject
from apps.students.models import StudentProfile
from apps.parents.models import ParentProfile, GuardianRelationship
from apps.teachers.models import TeacherProfile, TeacherAssignment
from apps.attendance.models import AttendanceRecord
from apps.enrollment.models import StudentEnrollment, EnrollmentStatus
from apps.assessments.models import AssessmentComponent, StudentMark


@pytest.mark.django_db
class TestTenantBulkSecurity:

    @pytest.fixture(autouse=True)
    def setup_tenants(self):
        # Tenant Alpha (Seattle Academy)
        self.school_alpha = School.objects.create(name="Alpha Academy", subdomain="alpha-bulk", code="ALPHA_BLK")
        self.ay_alpha = AcademicYear.objects.create(
            school=self.school_alpha, name="2016 E.C.", ethiopian_year=2016,
            gregorian_start_date=datetime.date(2023, 9, 12), gregorian_end_date=datetime.date(2024, 6, 30), is_active=True
        )
        self.period_alpha = AcademicPeriod.objects.create(
            school=self.school_alpha, academic_year=self.ay_alpha, name="Semester 1",
            start_date=self.ay_alpha.gregorian_start_date, end_date=datetime.date(2024, 1, 25), is_current=True
        )
        self.grade_alpha = Grade.objects.create(school=self.school_alpha, level=9, name="Grade 9 Alpha")
        self.stream_alpha = Stream.objects.create(school=self.school_alpha, name="General Alpha", code="GEN")
        self.section_alpha = Section.objects.create(school=self.school_alpha, grade=self.grade_alpha, stream=self.stream_alpha, name="9-A")
        self.subject_alpha = Subject.objects.create(school=self.school_alpha, grade=self.grade_alpha, stream=self.stream_alpha, name="Math Alpha", code="MATH9_A")

        self.user_stu_alpha = User.objects.create_user(username="stu_alpha_bulk", school=self.school_alpha, role=UserRole.STUDENT)
        self.student_alpha = StudentProfile.objects.create(
            school=self.school_alpha, user=self.user_stu_alpha, student_id="STU-A-001", first_name="Abebe", middle_name="K", gender="M"
        )
        self.enr_alpha = StudentEnrollment.objects.create(
            school=self.school_alpha, student=self.student_alpha, academic_year=self.ay_alpha,
            grade=self.grade_alpha, stream=self.stream_alpha, section=self.section_alpha, status=EnrollmentStatus.ACTIVE
        )

        self.user_tch_alpha = User.objects.create_user(username="tch_alpha_bulk", school=self.school_alpha, role=UserRole.TEACHER)
        self.teacher_alpha = TeacherProfile.objects.create(school=self.school_alpha, user=self.user_tch_alpha, employee_id="TCH-A-01")

        self.user_par_alpha = User.objects.create_user(username="par_alpha_bulk", school=self.school_alpha, role=UserRole.PARENT)
        self.parent_alpha = ParentProfile.objects.create(school=self.school_alpha, user=self.user_par_alpha, phone="+251911111111")

        # Tenant Beta (Addis Academy)
        self.school_beta = School.objects.create(name="Beta Academy", subdomain="beta-bulk", code="BETA_BLK")
        self.ay_beta = AcademicYear.objects.create(
            school=self.school_beta, name="2016 E.C.", ethiopian_year=2016,
            gregorian_start_date=datetime.date(2023, 9, 12), gregorian_end_date=datetime.date(2024, 6, 30), is_active=True
        )
        self.period_beta = AcademicPeriod.objects.create(
            school=self.school_beta, academic_year=self.ay_beta, name="Semester 1",
            start_date=self.ay_beta.gregorian_start_date, end_date=datetime.date(2024, 1, 25), is_current=True
        )
        self.grade_beta = Grade.objects.create(school=self.school_beta, level=9, name="Grade 9 Beta")
        self.stream_beta = Stream.objects.create(school=self.school_beta, name="General Beta", code="GEN")
        self.section_beta = Section.objects.create(school=self.school_beta, grade=self.grade_beta, stream=self.stream_beta, name="9-B")
        self.subject_beta = Subject.objects.create(school=self.school_beta, grade=self.grade_beta, stream=self.stream_beta, name="Math Beta", code="MATH9_B")

        self.user_stu_beta = User.objects.create_user(username="stu_beta_bulk", school=self.school_beta, role=UserRole.STUDENT)
        self.student_beta = StudentProfile.objects.create(
            school=self.school_beta, user=self.user_stu_beta, student_id="STU-B-001", first_name="Kebede", middle_name="T", gender="M"
        )
        self.enr_beta = StudentEnrollment.objects.create(
            school=self.school_beta, student=self.student_beta, academic_year=self.ay_beta,
            grade=self.grade_beta, stream=self.stream_beta, section=self.section_beta, status=EnrollmentStatus.ACTIVE
        )

        self.user_tch_beta = User.objects.create_user(username="tch_beta_bulk", school=self.school_beta, role=UserRole.TEACHER)
        self.teacher_beta = TeacherProfile.objects.create(school=self.school_beta, user=self.user_tch_beta, employee_id="TCH-B-01")

        self.user_par_beta = User.objects.create_user(username="par_beta_bulk", school=self.school_beta, role=UserRole.PARENT)
        self.parent_beta = ParentProfile.objects.create(school=self.school_beta, user=self.user_par_beta, phone="+251922222222")

    # A. Cross-school foreign-key assignment via save()
    def test_cross_school_foreign_key_assignment_save_blocked(self):
        with pytest.raises(ValidationError):
            Section.objects.create(
                school=self.school_alpha, grade=self.grade_beta, stream=self.stream_alpha, name="Infiltrated-Section"
            )

    # B. Cross-school bulk creation blocked
    def test_cross_school_bulk_create_blocked(self):
        batch = [
            Section(school=self.school_alpha, grade=self.grade_alpha, stream=self.stream_alpha, name="Good-Sec-1"),
            Section(school=self.school_alpha, grade=self.grade_beta, stream=self.stream_alpha, name="Bad-Sec-2"),
        ]
        with pytest.raises(ValidationError):
            Section.objects.bulk_create(batch)

        # Confirm atomicity: zero records were inserted
        assert not Section.objects.filter(name__startswith="Good-Sec-1").exists()
        assert not Section.objects.filter(name__startswith="Bad-Sec-2").exists()

    # C. Cross-school bulk updates blocked
    def test_cross_school_bulk_update_blocked(self):
        sec = Section.objects.create(school=self.school_alpha, grade=self.grade_alpha, stream=self.stream_alpha, name="Original-Sec")
        sec.grade = self.grade_beta
        with pytest.raises(ValidationError):
            Section.objects.bulk_update([sec], fields=['grade'])

        sec.refresh_from_db()
        assert sec.grade_id == self.grade_alpha.id

    # D. Student enrollment with foreign references blocked
    def test_cross_school_student_enrollment_blocked(self):
        with pytest.raises(ValidationError):
            StudentEnrollment.objects.create(
                school=self.school_alpha,
                student=self.student_beta,  # foreign student
                academic_year=self.ay_alpha,
                grade=self.grade_alpha,
                stream=self.stream_alpha,
                section=self.section_alpha
            )

    # E. Teacher assignment to another school's section blocked
    def test_cross_school_teacher_assignment_blocked(self):
        with pytest.raises(ValidationError):
            TeacherAssignment.objects.create(
                school=self.school_alpha,
                academic_year=self.ay_alpha,
                teacher=self.teacher_beta,  # foreign teacher
                section=self.section_alpha,
                subject=self.subject_alpha
            )

    # F. Subject assignment across schools blocked
    def test_cross_school_subject_assignment_blocked(self):
        with pytest.raises(ValidationError):
            Subject.objects.create(
                school=self.school_alpha,
                grade=self.grade_beta,  # foreign grade
                stream=self.stream_alpha,
                name="Illegal Subject",
                code="ILL9"
            )

    # G. Parent-to-student relationship substitution blocked
    def test_parent_to_student_substitution_blocked(self):
        # Alpha parent attempting to link to Beta student
        with pytest.raises(ValidationError):
            GuardianRelationship.objects.create(
                school=self.school_alpha,
                parent=self.parent_alpha,
                student=self.student_beta,  # foreign student
                is_primary=True
            )

        # Bulk creation attempt
        gr_bad = GuardianRelationship(
            school=self.school_alpha,
            parent=self.parent_alpha,
            student=self.student_beta,
            is_primary=True
        )
        with pytest.raises(ValidationError):
            GuardianRelationship.objects.bulk_create([gr_bad])

    # H. Attendance records associated with another school's student blocked
    def test_cross_school_attendance_blocked(self):
        att_bad = AttendanceRecord(
            school=self.school_alpha,
            section=self.section_alpha,
            student=self.student_beta,  # foreign student
            date=datetime.date.today(),
            status='PRESENT'
        )
        with pytest.raises(ValidationError):
            AttendanceRecord.objects.bulk_create([att_bad])

    # I. Assessment and grade relationships across schools blocked
    def test_cross_school_assessment_and_marks_blocked(self):
        comp = AssessmentComponent.objects.create(
            school=self.school_alpha, academic_year=self.ay_alpha, period=self.period_alpha,
            subject=self.subject_alpha, name="Quiz 1", weight=Decimal('10.0')
        )
        mark_bad = StudentMark(
            school=self.school_alpha,
            enrollment=self.enr_beta,  # foreign enrollment from Beta
            assessment_component=comp,
            mark_value=Decimal('9.5')
        )
        with pytest.raises(ValidationError):
            StudentMark.objects.bulk_create([mark_bad])

    # J. QuerySet.update() cross-tenant foreign key blocked
    def test_queryset_update_cross_tenant_fk_blocked(self):
        sec = Section.objects.create(school=self.school_alpha, grade=self.grade_alpha, stream=self.stream_alpha, name="Update-Sec")
        with pytest.raises(ValidationError):
            Section.objects.filter(id=sec.id).update(grade=self.grade_beta)

        sec.refresh_from_db()
        assert sec.grade_id == self.grade_alpha.id

    # K. Legitimate same-school bulk operations verified
    def test_legitimate_same_school_bulk_operations_work(self):
        # Bulk create same-school sections
        secs = [
            Section(school=self.school_alpha, grade=self.grade_alpha, stream=self.stream_alpha, name=f"Legit-{i}")
            for i in range(5)
        ]
        created = Section.objects.bulk_create(secs)
        assert len(created) == 5
        assert Section.objects.filter(school=self.school_alpha, name__startswith="Legit-").count() == 5

        # Bulk update same-school
        for s in created:
            s.capacity = 50
        Section.objects.bulk_update(created, fields=['capacity'])
        assert Section.objects.filter(school=self.school_alpha, name__startswith="Legit-", capacity=50).count() == 5

        # QuerySet update same-school
        Section.objects.filter(school=self.school_alpha, name__startswith="Legit-").update(shift="MORNING")
        assert Section.objects.filter(school=self.school_alpha, name__startswith="Legit-", shift="MORNING").count() == 5

