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
from apps.teachers.models import TeacherProfile, TeacherRubricEvaluation, RubricType
from apps.assessments.models import (
    StudentMonitoringSheet, StudentMonitoringEntry, PerformanceRating,
    AcademicIntervention, InterventionType, InterventionStatus,
    AssessmentComponent, StudentMark
)

User = get_user_model()


class AcademicCommandCenterTests(TestCase):
    """
    Automated test suite for the Executive Academic Leadership Command Center.
    Verifies that the platform answers the 4 executive management questions:
    1. Which students are struggling academically right now?
    2. What is the school doing to help those students?
    3. Are our teachers preparing and delivering quality education?
    4. Are our interventions and supervision actually improving academic performance?
    """

    def setUp(self):
        self.client = Client()
        self.school = School.objects.create(
            name="Seattle Academy",
            code="SEA_ACADEMY",
            calendar_preference="GREGORIAN"
        )

        # Admin user (Executive Leadership)
        self.admin = User.objects.create_superuser(
            username="admin_seattle",
            email="admin@seattleacademy.edu.et",
            password="adminpassword123",
            role=UserRole.SCHOOL_ADMIN,
            school=self.school,
            first_name="Academic",
            last_name="Director"
        )

        # Teacher user
        self.teacher_user = User.objects.create_user(
            username="teacher_almaz",
            email="almaz@seattleacademy.edu.et",
            password="teacherpassword123",
            role=UserRole.TEACHER,
            school=self.school,
            first_name="Almaz",
            last_name="Tadesse"
        )
        self.teacher_profile = TeacherProfile.objects.create(
            school=self.school,
            user=self.teacher_user,
            employee_id="EMP-ALMAZ-01",
            qualification="B.Ed Mathematics",
            specialization="Mathematics"
        )

        # Academic Structure
        self.academic_year = AcademicYear.objects.create(
            school=self.school,
            name="2026/2027",
            ethiopian_year=2019,
            gregorian_start_date=datetime.date(2026, 9, 11),
            gregorian_end_date=datetime.date(2027, 6, 30),
            is_active=True
        )
        self.period = AcademicPeriod.objects.create(
            school=self.school,
            academic_year=self.academic_year,
            name="Semester 1",
            start_date=self.academic_year.gregorian_start_date,
            end_date=datetime.date(2027, 1, 31),
            is_current=True
        )

        self.grade = Grade.objects.create(
            school=self.school,
            name="Grade 10",
            level=10
        )
        self.stream = Stream.objects.create(
            school=self.school,
            name="Natural Science",
            code="NS"
        )
        self.section = Section.objects.create(
            school=self.school,
            grade=self.grade,
            stream=self.stream,
            name="Section A"
        )
        self.math_subject = Subject.objects.create(
            school=self.school,
            name="Mathematics",
            code="MATH10",
            grade=self.grade,
            stream=self.stream
        )

        # Students
        self.student_user_struggling = User.objects.create_user(
            username="student_dawit_acc",
            email="dawit_acc@seattle.edu.et",
            role=UserRole.STUDENT,
            school=self.school,
            first_name="Dawit",
            last_name="Kebede"
        )
        self.student_struggling = StudentProfile.objects.create(
            user=self.student_user_struggling,
            school=self.school,
            first_name="Dawit",
            last_name="Kebede",
            student_id="SEA-10-001",
            admission_number="SEA-10-001",
            gender="M"
        )
        self.enrollment_struggling = StudentEnrollment.objects.create(
            school=self.school,
            student=self.student_struggling,
            academic_year=self.academic_year,
            grade=self.grade,
            stream=self.stream,
            section=self.section,
            status=EnrollmentStatus.ACTIVE
        )

        self.student_user_recovering = User.objects.create_user(
            username="student_hanan_acc",
            email="hanan_acc@seattle.edu.et",
            role=UserRole.STUDENT,
            school=self.school,
            first_name="Hanan",
            last_name="Mohammed"
        )
        self.student_recovering = StudentProfile.objects.create(
            user=self.student_user_recovering,
            school=self.school,
            first_name="Hanan",
            last_name="Mohammed",
            student_id="SEA-10-002",
            admission_number="SEA-10-002",
            gender="F"
        )
        self.enrollment_recovering = StudentEnrollment.objects.create(
            school=self.school,
            student=self.student_recovering,
            academic_year=self.academic_year,
            grade=self.grade,
            stream=self.stream,
            section=self.section,
            status=EnrollmentStatus.ACTIVE
        )

    def test_access_control(self):
        """Only Leadership/Admins can access the Executive Command Center."""
        url = reverse('assessments:academic_command_center')
        
        # Unauthorized client redirected
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)

        # Admin client succeeds
        self.client.force_login(self.admin)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'assessments/academic_command_center.html')

    def test_question_1_struggling_students_radar(self):
        """Question 1: Real-time detection of struggling students via N/P ratings & low marks."""
        # Create a monitoring sheet where Dawit gets N and P
        sheet = StudentMonitoringSheet.objects.create(
            school=self.school,
            academic_year=self.academic_year,
            period=self.period,
            teacher=self.teacher_user,
            subject=self.math_subject,
            section=self.section,
            date=datetime.date.today(),
            week_label="Week 1-2"
        )
        StudentMonitoringEntry.objects.create(
            school=self.school,
            sheet=sheet,
            student=self.student_struggling,
            overall_performance=PerformanceRating.POOR,
            attendance_punctuality=PerformanceRating.NEEDS_IMPROVEMENT,
            homework_activities=PerformanceRating.POOR,
            learning_progress=PerformanceRating.POOR
        )

        self.client.force_login(self.admin)
        response = self.client.get(reverse('assessments:academic_command_center'))
        self.assertEqual(response.status_code, 200)

        # Dawit must be in at-risk list
        at_risk = response.context['at_risk_students']
        self.assertTrue(any(item['student'].id == self.student_struggling.id for item in at_risk))
        dawit_data = next(item for item in at_risk if item['student'].id == self.student_struggling.id)
        self.assertIn('Attendance / Punctuality', dawit_data['concerns_list'])
        self.assertIn('Homework / Tasks', dawit_data['concerns_list'])
        self.assertEqual(response.context['total_at_risk_count'], 1)

    def test_question_2_intervention_pipeline_and_unaddressed_gap(self):
        """Question 2: Institutional tracking of interventions and unaddressed alert."""
        # Create an unaddressed struggling student
        sheet = StudentMonitoringSheet.objects.create(
            school=self.school,
            academic_year=self.academic_year,
            period=self.period,
            teacher=self.teacher_user,
            subject=self.math_subject,
            section=self.section,
            date=datetime.date.today()
        )
        entry = StudentMonitoringEntry.objects.create(
            school=self.school,
            sheet=sheet,
            student=self.student_struggling,
            overall_performance=PerformanceRating.NEEDS_IMPROVEMENT
        )

        self.client.force_login(self.admin)
        response = self.client.get(reverse('assessments:academic_command_center'))
        # Must show 1 unaddressed student alert
        self.assertEqual(response.context['unaddressed_count'], 1)

        # Now prescribe intervention
        intervention = AcademicIntervention.objects.create(
            school=self.school,
            student=self.student_struggling,
            enrollment=self.enrollment_struggling,
            subject=self.math_subject,
            academic_year=self.academic_year,
            period=self.period,
            trigger_score=Decimal('50.00'),
            intervention_type=InterventionType.TUTORIAL,
            status=InterventionStatus.IN_PROGRESS,
            assigned_teacher=self.teacher_user,
            action_plan="Weekly Saturday remedial class in algebra"
        )
        entry.intervention = intervention
        entry.save()

        # Re-query
        response = self.client.get(reverse('assessments:academic_command_center'))
        self.assertEqual(response.context['active_interventions_count'], 1)
        self.assertEqual(response.context['unaddressed_count'], 0)
        self.assertEqual(response.context['action_coverage_pct'], 100.0)

    def test_question_3_teacher_instructional_quality_qa(self):
        """Question 3: Rigor of lesson planning, classroom execution, and exam construction."""
        # Create a Form 1 evaluation (Lesson Planning: 18 / 20 = 90% -> Excellent)
        TeacherRubricEvaluation.objects.create(
            school=self.school,
            teacher=self.teacher_profile,
            evaluator=self.admin,
            rubric_type=RubricType.LESSON_PLAN_DESIGN,
            evaluation_date=datetime.date.today(),
            academic_year=self.academic_year,
            subject=self.math_subject,
            scores={
                'alignment_with_learning_objectives': 4,
                'coverage_of_lower_order_thinking': 4,
                'coverage_of_higher_order_thinking': 4,
                'differentiation_of_cognitive_levels': 3,
                'variety_of_question_types': 3,
            }
        )

        # Create a Form 2 evaluation (Classroom Observation: 13 / 16 = 81.25% -> Proficient)
        TeacherRubricEvaluation.objects.create(
            school=self.school,
            teacher=self.teacher_profile,
            evaluator=self.admin,
            rubric_type=RubricType.LESSON_IMPLEMENTATION,
            evaluation_date=datetime.date.today(),
            academic_year=self.academic_year,
            subject=self.math_subject,
            scores={
                'engagement_in_assessment': 4,
                'feedback_for_students_parents': 3,
                'use_of_data_monitoring_progress': 3,
                'use_of_data_informing_future_lessons': 3,
            }
        )

        self.client.force_login(self.admin)
        response = self.client.get(reverse('assessments:academic_command_center'))
        self.assertEqual(response.status_code, 200)

        # Verify averages
        self.assertEqual(response.context['lp_avg_score'], 18.0)
        self.assertEqual(response.context['lp_avg_pct'], 90.0)
        self.assertEqual(response.context['impl_avg_score'], 13.0)
        self.assertEqual(response.context['impl_avg_pct'], 81.2)
        self.assertEqual(response.context['supervision_coverage_pct'], 100.0)

    def test_question_4_closed_loop_performance_recovery(self):
        """Question 4: Proving academic recovery from N/P to S/E and retest score gains."""
        # 1. Initial monitoring entry: Hanan gets N
        sheet1 = StudentMonitoringSheet.objects.create(
            school=self.school,
            academic_year=self.academic_year,
            period=self.period,
            teacher=self.teacher_user,
            subject=self.math_subject,
            section=self.section,
            date=datetime.date.today() - datetime.timedelta(days=14),
            week_label="Week 1-2"
        )
        StudentMonitoringEntry.objects.create(
            school=self.school,
            sheet=sheet1,
            student=self.student_recovering,
            overall_performance=PerformanceRating.NEEDS_IMPROVEMENT
        )

        # 2. Subsequent monitoring entry: Hanan improves to S
        sheet2 = StudentMonitoringSheet.objects.create(
            school=self.school,
            academic_year=self.academic_year,
            period=self.period,
            teacher=self.teacher_user,
            subject=self.math_subject,
            section=self.section,
            date=datetime.date.today(),
            week_label="Week 3-4"
        )
        StudentMonitoringEntry.objects.create(
            school=self.school,
            sheet=sheet2,
            student=self.student_recovering,
            overall_performance=PerformanceRating.SATISFACTORY
        )

        # 3. An intervention with measured follow-up score gain: 45% -> 68% (+23% gain)
        AcademicIntervention.objects.create(
            school=self.school,
            student=self.student_recovering,
            enrollment=self.enrollment_recovering,
            subject=self.math_subject,
            academic_year=self.academic_year,
            period=self.period,
            trigger_score=Decimal('45.00'),
            follow_up_score=Decimal('68.00'),
            status=InterventionStatus.RESOLVED,
            outcome_notes="Mastered quadratic equations after tutorial sessions."
        )

        self.client.force_login(self.admin)
        response = self.client.get(reverse('assessments:academic_command_center'))
        self.assertEqual(response.status_code, 200)

        # Recovery rate should be 100% (1 of 1 recovered)
        self.assertEqual(response.context['effective_recovery_rate'], 100.0)
        self.assertEqual(response.context['monitored_recovery_count'], 1)
        self.assertEqual(response.context['avg_score_gain'], 23.0)
        self.assertGreaterEqual(response.context['academic_health_index'], 70.0)
