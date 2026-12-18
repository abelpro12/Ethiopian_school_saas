import datetime
from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model

from apps.schools.models import School
from apps.accounts.models import UserRole
from apps.academics.models import (
    AcademicYear, AcademicPeriod, Grade, Stream, Section, Subject
)
from apps.students.models import StudentProfile
from apps.enrollment.models import StudentEnrollment, EnrollmentStatus
from apps.teachers.models import (
    TeacherProfile, TeacherAssignment, TeacherRubricEvaluation, RubricType
)
from apps.assessments.models import (
    StudentMonitoringSheet, StudentMonitoringEntry, PerformanceRating,
    AcademicIntervention, InterventionType, InterventionStatus,
    AssessmentComponent
)

User = get_user_model()


class OwnerQAVerificationTests(TestCase):
    """
    Rigorously verifies the 7 questions raised by school leadership:
    1. Does teacher's My Subjects load the correct enrolled students?
    2. Can a teacher access only assigned classes and subjects?
    3. Can N/P ratings generate actual intervention records?
    4. Can the Principal see school-wide monitoring results?
    5. Can teachers access their own evaluation feedback without modifying it?
    6. Are the A4 printouts faithful to the original paper forms?
    7. Does every database query enforce school-level isolation?
    """

    def setUp(self):
        self.client = Client()

        # Tenant 1: Seattle Academy
        self.school1 = School.objects.create(
            name="Seattle Academy",
            subdomain="seattle-qa",
            code="SEA_QA_01",
            calendar_preference="GREGORIAN"
        )

        # Tenant 2: Addis International School (for multi-tenant isolation tests)
        self.school2 = School.objects.create(
            name="Addis International School",
            subdomain="addis-qa",
            code="ADDIS_QA_02",
            calendar_preference="GREGORIAN"
        )

        # School 1 Academic Year & Period
        self.ay1 = AcademicYear.objects.create(
            school=self.school1,
            name="2026/2027",
            ethiopian_year=2019,
            gregorian_start_date=datetime.date(2026, 9, 1),
            gregorian_end_date=datetime.date(2027, 6, 30),
            is_active=True
        )
        self.period1 = AcademicPeriod.objects.create(
            school=self.school1,
            academic_year=self.ay1,
            name="Semester 1",
            start_date=self.ay1.gregorian_start_date,
            end_date=datetime.date(2027, 1, 30),
            is_current=True
        )

        # School 1 Grade, Stream, Sections, Subjects
        self.grade10 = Grade.objects.create(school=self.school1, name="10", level=10)
        self.stream = Stream.objects.create(school=self.school1, name="General", code="GEN")
        self.section10A = Section.objects.create(school=self.school1, grade=self.grade10, stream=self.stream, name="10-A")
        self.section10B = Section.objects.create(school=self.school1, grade=self.grade10, stream=self.stream, name="10-B")

        self.math_subj = Subject.objects.create(school=self.school1, grade=self.grade10, name="Mathematics", code="MATH10", stream=self.stream)
        self.physics_subj = Subject.objects.create(school=self.school1, grade=self.grade10, name="Physics", code="PHYS10", stream=self.stream)

        # School 1 Principal
        self.principal1 = User.objects.create_user(
            username="principal_seattle",
            email="principal@seattle.edu.et",
            password="pass123",
            role=UserRole.PRINCIPAL,
            school=self.school1,
            first_name="Dr. Solomon",
            last_name="AcademicDirector"
        )

        # School 1 Teacher 1 (Abebe - assigned to 10-A Math)
        self.teacher_user1 = User.objects.create_user(
            username="teacher_abebe",
            email="abebe@seattle.edu.et",
            password="pass123",
            role=UserRole.TEACHER,
            school=self.school1,
            first_name="Abebe",
            last_name="Bikila"
        )
        self.teacher_profile1 = TeacherProfile.objects.create(
            user=self.teacher_user1,
            school=self.school1,
            employee_id="TCH-001"
        )
        self.assignment1 = TeacherAssignment.objects.create(
            school=self.school1,
            academic_year=self.ay1,
            teacher=self.teacher_profile1,
            section=self.section10A,
            subject=self.math_subj
        )

        # School 1 Teacher 2 (Tigist - assigned to 10-B Physics)
        self.teacher_user2 = User.objects.create_user(
            username="teacher_tigist",
            email="tigist@seattle.edu.et",
            password="pass123",
            role=UserRole.TEACHER,
            school=self.school1,
            first_name="Tigist",
            last_name="Assefa"
        )
        self.teacher_profile2 = TeacherProfile.objects.create(
            user=self.teacher_user2,
            school=self.school1,
            employee_id="TCH-002"
        )
        self.assignment2 = TeacherAssignment.objects.create(
            school=self.school1,
            academic_year=self.ay1,
            teacher=self.teacher_profile2,
            section=self.section10B,
            subject=self.physics_subj
        )

        # Students in School 1:
        # Student A in Section 10-A
        self.stud_user_a = User.objects.create_user(
            username="stud_a", school=self.school1, role=UserRole.STUDENT, first_name="Kassahun", last_name="Desta"
        )
        self.student_a = StudentProfile.objects.create(
            school=self.school1, user=self.stud_user_a, first_name="Kassahun", last_name="Desta", student_id="SEA-10A-01", admission_number="ADM-001"
        )
        self.enr_a = StudentEnrollment.objects.create(
            school=self.school1, student=self.student_a, academic_year=self.ay1, grade=self.grade10, stream=self.stream, section=self.section10A, status=EnrollmentStatus.ACTIVE
        )

        # Student B in Section 10-B
        self.stud_user_b = User.objects.create_user(
            username="stud_b", school=self.school1, role=UserRole.STUDENT, first_name="Bethlehem", last_name="Tadesse"
        )
        self.student_b = StudentProfile.objects.create(
            school=self.school1, user=self.stud_user_b, first_name="Bethlehem", last_name="Tadesse", student_id="SEA-10B-01", admission_number="ADM-002"
        )
        self.enr_b = StudentEnrollment.objects.create(
            school=self.school1, student=self.student_b, academic_year=self.ay1, grade=self.grade10, stream=self.stream, section=self.section10B, status=EnrollmentStatus.ACTIVE
        )

        # Assessment Component for 10-A Math
        self.comp_math = AssessmentComponent.objects.create(
            school=self.school1, academic_year=self.ay1, period=self.period1, subject=self.math_subj, name="Midterm", weight=Decimal('20.0'), max_marks=Decimal('20.0')
        )

        # Tenant 2 (Addis International School) setup
        self.ay2 = AcademicYear.objects.create(
            school=self.school2, name="2026/2027", ethiopian_year=2019,
            gregorian_start_date=datetime.date(2026, 9, 1), gregorian_end_date=datetime.date(2027, 6, 30), is_active=True
        )
        self.period2 = AcademicPeriod.objects.create(
            school=self.school2, academic_year=self.ay2, name="Semester 1 S2",
            start_date=self.ay2.gregorian_start_date, end_date=datetime.date(2027, 1, 30), is_current=True
        )
        self.grade_s2 = Grade.objects.create(school=self.school2, name="11", level=11)
        self.stream_s2 = Stream.objects.create(school=self.school2, name="Natural Science", code="NAT")
        self.sec_s2 = Section.objects.create(school=self.school2, grade=self.grade_s2, stream=self.stream_s2, name="11-A")
        self.subj_s2 = Subject.objects.create(school=self.school2, grade=self.grade_s2, name="Chemistry", code="CHEM11", stream=self.stream_s2)
        self.stud_user_s2 = User.objects.create_user(
            username="stud_s2", school=self.school2, role=UserRole.STUDENT, first_name="Foreign", last_name="Student"
        )
        self.student_s2 = StudentProfile.objects.create(
            school=self.school2, user=self.stud_user_s2, first_name="Foreign", last_name="Student", student_id="ADD-11-01", admission_number="ADD-001"
        )
        self.enr_s2 = StudentEnrollment.objects.create(
            school=self.school2, student=self.student_s2, academic_year=self.ay2, grade=self.grade_s2, stream=self.stream_s2, section=self.sec_s2, status=EnrollmentStatus.ACTIVE
        )

    # --------------------------------------------------------------------------
    # 1. Does the teacher's My Subjects page load the correct enrolled students?
    # --------------------------------------------------------------------------
    def test_teacher_my_subjects_and_enrolled_students(self):
        self.client.force_login(self.teacher_user1)

        # 1a. My Subjects lists exactly Abebe's assignment (10-A Math)
        resp_subjects = self.client.get(reverse('teachers:subjects'))
        self.assertEqual(resp_subjects.status_code, 200)
        self.assertContains(resp_subjects, "MATH10")
        self.assertContains(resp_subjects, "10-A")
        # Abebe is not assigned to PHYS10 or 10-B
        self.assertNotContains(resp_subjects, "PHYS10")

        # 1b. Mark Entry Grid loads exactly the students enrolled in 10-A
        grid_url = reverse('assessments:mark_entry_grid', kwargs={'section_id': self.section10A.id, 'subject_id': self.math_subj.id})
        resp_grid = self.client.get(grid_url)
        self.assertEqual(resp_grid.status_code, 200)
        self.assertContains(resp_grid, self.student_a.full_name) # Kassahun Desta is in 10-A
        self.assertNotContains(resp_grid, self.student_b.full_name) # Bethlehem Tadesse is in 10-B, NOT 10-A

    # --------------------------------------------------------------------------
    # 2. Can a teacher access only assigned classes and subjects?
    # --------------------------------------------------------------------------
    def test_teacher_access_restricted_to_assigned_classes_and_subjects(self):
        self.client.force_login(self.teacher_user1)

        # Abebe attempts to access 10-B Physics (assigned to Tigist)
        forbidden_grid_url = reverse('assessments:mark_entry_grid', kwargs={'section_id': self.section10B.id, 'subject_id': self.physics_subj.id})
        resp = self.client.get(forbidden_grid_url)
        # Should be redirected away with error message
        self.assertEqual(resp.status_code, 302)

        # Abebe attempts to access Teacher Assignment ID 2 (which belongs to Tigist)
        forbidden_manage_url = reverse('teachers:assessments', kwargs={'assignment_id': self.assignment2.id})
        resp_manage = self.client.get(forbidden_manage_url)
        self.assertEqual(resp_manage.status_code, 302)

        # Abebe attempts to edit Tigist's monitoring sheet
        tigist_sheet = StudentMonitoringSheet.objects.create(
            school=self.school1,
            academic_year=self.ay1,
            period=self.period1,
            section=self.section10B,
            subject=self.physics_subj,
            teacher=self.teacher_user2,
            date=datetime.date(2026, 10, 31)
        )
        forbidden_sheet_url = reverse('assessments:monitoring_sheet_entry', kwargs={'sheet_id': tigist_sheet.id})
        resp_sheet = self.client.get(forbidden_sheet_url)
        self.assertEqual(resp_sheet.status_code, 302) # unauthorized redirect

    # --------------------------------------------------------------------------
    # 3. Can N/P ratings generate actual intervention records?
    # --------------------------------------------------------------------------
    def test_np_ratings_generate_actual_intervention_records(self):
        self.client.force_login(self.teacher_user1)

        # Create sheet and entry
        sheet = StudentMonitoringSheet.objects.create(
            school=self.school1,
            academic_year=self.ay1,
            period=self.period1,
            section=self.section10A,
            subject=self.math_subj,
            teacher=self.teacher_user1,
            date=datetime.date(2026, 10, 31)
        )
        entry = StudentMonitoringEntry.objects.create(
            school=self.school1,
            sheet=sheet,
            student=self.student_a,
            overall_performance=PerformanceRating.NEEDS_IMPROVEMENT # 'N'
        )
        self.assertTrue(entry.intervention_needed, "Rating N must auto-set intervention_needed=True")

        # Call endpoint to generate actual AcademicIntervention
        create_int_url = reverse('assessments:create_intervention_from_monitoring', kwargs={'entry_id': entry.id})
        post_data = {
            'intervention_type': InterventionType.TUTORIAL,
            'scheduled_date': '2026-11-06',
            'action_plan': 'Prescribed 2-week remedial tutorial on quadratic formulas and daily worksheets.'
        }
        resp = self.client.post(create_int_url, post_data)
        self.assertEqual(resp.status_code, 302)

        # Verify AcademicIntervention was created in database
        entry.refresh_from_db()
        self.assertIsNotNone(entry.intervention)
        intervention = entry.intervention
        self.assertEqual(intervention.student, self.student_a)
        self.assertEqual(intervention.subject, self.math_subj)
        self.assertEqual(intervention.assigned_teacher, self.teacher_user1)
        self.assertEqual(intervention.intervention_type, InterventionType.TUTORIAL)
        self.assertEqual(intervention.status, InterventionStatus.IDENTIFIED)
        self.assertIn("quadratic formulas", intervention.action_plan)

    # --------------------------------------------------------------------------
    # 4. Can the Principal see school-wide monitoring results?
    # --------------------------------------------------------------------------
    def test_principal_sees_school_wide_monitoring_and_command_center(self):
        # Create sheets under Teacher Abebe AND Teacher Tigist
        StudentMonitoringSheet.objects.create(
            school=self.school1, academic_year=self.ay1, period=self.period1,
            section=self.section10A, subject=self.math_subj, teacher=self.teacher_user1, date=datetime.date(2026, 10, 31)
        )
        StudentMonitoringSheet.objects.create(
            school=self.school1, academic_year=self.ay1, period=self.period1,
            section=self.section10B, subject=self.physics_subj, teacher=self.teacher_user2, date=datetime.date(2026, 10, 31)
        )

        self.client.force_login(self.principal1)

        # Principal monitoring dashboard displays both sheets
        resp_mon = self.client.get(reverse('assessments:student_monitoring'))
        self.assertEqual(resp_mon.status_code, 200)
        self.assertContains(resp_mon, "10-A")
        self.assertContains(resp_mon, "10-B")
        self.assertContains(resp_mon, "Abebe Bikila")
        self.assertContains(resp_mon, "Tigist Assefa")

        # Principal visits Academic Command Center
        resp_cc = self.client.get(reverse('assessments:academic_command_center'))
        self.assertEqual(resp_cc.status_code, 200)
        self.assertContains(resp_cc, "Academic Leadership Command Center")
        self.assertContains(resp_cc, "Management Question 1")
        self.assertContains(resp_cc, "Management Question 2")
        self.assertContains(resp_cc, "Management Question 3")
        self.assertContains(resp_cc, "Management Question 4")

    # --------------------------------------------------------------------------
    # 5. Can teachers access their own evaluation feedback without modifying it?
    # --------------------------------------------------------------------------
    def test_teacher_can_access_own_feedback_read_only(self):
        # Principal evaluates Abebe
        evaluation = TeacherRubricEvaluation.objects.create(
            school=self.school1,
            teacher=self.teacher_profile1,
            evaluator=self.principal1,
            rubric_type=RubricType.LESSON_PLAN_DESIGN,
            evaluation_date=datetime.date(2026, 10, 31),
            scores={'alignment_with_learning_objectives': 4, 'coverage_of_lower_order_thinking': 4},
            strengths="Excellent lesson structure and clear cognitive progression.",
            areas_for_improvement="Include more formative peer checks.",
            action_plan="Participate in November peer assessment webinar."
        )

        self.client.force_login(self.teacher_user1)

        # 5a. Teacher Abebe can view his own evaluation detail report
        detail_url = reverse('teachers:rubric_evaluation_detail', kwargs={'pk': evaluation.id})
        resp_detail = self.client.get(detail_url)
        self.assertEqual(resp_detail.status_code, 200)
        self.assertContains(resp_detail, "Excellent lesson structure")
        self.assertContains(resp_detail, "Participate in November peer assessment webinar")

        # 5b. Teacher Abebe CANNOT create or conduct evaluations (only admin/director can)
        create_url = reverse('teachers:create_rubric_evaluation', kwargs={'rubric_type': 'LESSON_PLAN_DESIGN'})
        resp_create = self.client.get(create_url)
        self.assertEqual(resp_create.status_code, 302) # blocked with redirect

        # 5c. Teacher Abebe CANNOT view another teacher's evaluation
        tigist_eval = TeacherRubricEvaluation.objects.create(
            school=self.school1,
            teacher=self.teacher_profile2,
            evaluator=self.principal1,
            rubric_type=RubricType.LESSON_IMPLEMENTATION,
            evaluation_date=datetime.date(2026, 10, 31)
        )
        forbidden_detail_url = reverse('teachers:rubric_evaluation_detail', kwargs={'pk': tigist_eval.id})
        resp_forbid = self.client.get(forbidden_detail_url)
        self.assertEqual(resp_forbid.status_code, 302) # Permission denied

    # --------------------------------------------------------------------------
    # 6. Are the A4 printouts faithful to the original paper forms?
    # --------------------------------------------------------------------------
    def test_a4_printouts_faithful_to_original_paper_forms(self):
        self.client.force_login(self.teacher_user1)

        sheet = StudentMonitoringSheet.objects.create(
            school=self.school1, academic_year=self.ay1, period=self.period1,
            section=self.section10A, subject=self.math_subj, teacher=self.teacher_user1,
            date=datetime.date(2026, 10, 31), week_label="Bi-Weekly Performance Sheet"
        )
        StudentMonitoringEntry.objects.create(
            school=self.school1, sheet=sheet, student=self.student_a, overall_performance=PerformanceRating.NEEDS_IMPROVEMENT
        )

        # 6a. Form 5: Student Monitoring Sheet A4 Printout
        print_sheet_url = reverse('assessments:print_official_monitoring_sheet', kwargs={'sheet_id': sheet.id})
        resp_sheet = self.client.get(print_sheet_url)
        self.assertEqual(resp_sheet.status_code, 200)
        self.assertContains(resp_sheet, "size: A4 portrait")
        self.assertContains(resp_sheet, "STUDENTS' PERFORMANCE MONITORING SHEET")
        self.assertContains(resp_sheet, "Attendance and Punctuality")
        self.assertContains(resp_sheet, "Learning Participation")
        self.assertContains(resp_sheet, "Response to Teacher Que.")
        self.assertContains(resp_sheet, "Asking Que.")
        self.assertContains(resp_sheet, "Home Work and Class Activities")
        self.assertContains(resp_sheet, "Learning Progress")
        self.assertContains(resp_sheet, "Remarks / Action")
        self.assertContains(resp_sheet, "Subject Teacher Name:")
        self.assertContains(resp_sheet, "Department Check:")
        self.assertContains(resp_sheet, "Take some intervention for those students fall under N &amp; P.")

        # 6b. Forms 1-3: Teacher Rubric Official Supervisory A4 Printout
        self.client.force_login(self.principal1)
        evaluation = TeacherRubricEvaluation.objects.create(
            school=self.school1, teacher=self.teacher_profile1, evaluator=self.principal1,
            rubric_type=RubricType.LESSON_PLAN_DESIGN, evaluation_date=datetime.date(2026, 10, 31),
            scores={'alignment_with_learning_objectives': 4},
            strengths="Clear learning outcomes", areas_for_improvement="More formative checks", action_plan="Attend PD"
        )
        print_eval_url = reverse('teachers:print_official_rubric_evaluation', kwargs={'pk': evaluation.id})
        resp_eval = self.client.get(print_eval_url)
        self.assertEqual(resp_eval.status_code, 200)
        self.assertContains(resp_eval, "size: A4 portrait")
        self.assertContains(resp_eval, "Official Supervisory Appraisal Report")
        self.assertContains(resp_eval, "FORMATIVE ASSESSMENT DESIGN IN LESSON PLANNING")
        self.assertContains(resp_eval, "Teacher Name:")
        self.assertContains(resp_eval, "Commendable Strengths")
        self.assertContains(resp_eval, "Areas for Pedagogical Growth")
        self.assertContains(resp_eval, "Supervisory Action Plan")
        self.assertContains(resp_eval, "Evaluator Signature:")

    # --------------------------------------------------------------------------
    # 7. Does every database query enforce school-level isolation?
    # --------------------------------------------------------------------------
    def test_database_queries_enforce_school_level_isolation(self):
        # Create objects in Tenant 2 (Addis International School)
        sheet_s2 = StudentMonitoringSheet.objects.create(
            school=self.school2, academic_year=self.ay2,
            section=self.sec_s2, subject=self.subj_s2, teacher=self.stud_user_s2, date=datetime.date(2026, 10, 31)
        )
        entry_s2 = StudentMonitoringEntry.objects.create(
            school=self.school2, sheet=sheet_s2, student=self.student_s2, overall_performance=PerformanceRating.POOR
        )
        int_s2 = AcademicIntervention.objects.create(
            school=self.school2, student=self.student_s2, enrollment=self.enr_s2, subject=self.subj_s2,
            academic_year=self.ay2, period=self.period2, trigger_score=Decimal('45.0'), action_plan="Tenant 2 plan"
        )

        # Log in as School 1 Principal
        self.client.force_login(self.principal1)

        # 7a. School 1 monitoring dashboard must NOT contain School 2 sheet
        resp_mon = self.client.get(reverse('assessments:student_monitoring'))
        self.assertNotContains(resp_mon, "Foreign Student")
        self.assertNotContains(resp_mon, "CHEM11")

        # 7b. School 1 Interventions hub must NOT contain School 2 intervention
        resp_int = self.client.get(reverse('assessments:interventions'))
        self.assertNotContains(resp_int, "Tenant 2 plan")
        self.assertNotContains(resp_int, "Foreign Student")

        # 7c. Direct URL lookup with School 2 ID returns 404 for School 1 user
        forbidden_sheet_url = reverse('assessments:monitoring_sheet_entry', kwargs={'sheet_id': sheet_s2.id})
        resp_forbidden_sheet = self.client.get(forbidden_sheet_url)
        self.assertEqual(resp_forbidden_sheet.status_code, 404)

        # 7d. Model-level tenant save enforcement: saving a TenantAwareModel without school raises ValueError
        with self.assertRaises(ValueError):
            StudentMonitoringSheet.objects.create(
                school=None, academic_year=self.ay1, section=self.section10A, subject=self.math_subj, teacher=self.teacher_user1
            )
