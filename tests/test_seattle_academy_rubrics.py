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
    AcademicIntervention, InterventionType, InterventionStatus
)
from apps.teachers.rubric_definitions import (
    ALL_TEACHER_RUBRICS, FORMATIVE_DESIGN_RUBRIC,
    FORMATIVE_PRACTICE_RUBRIC, EXAM_EVALUATION_RUBRIC,
    calculate_rubric_performance_level, STUDENT_PERFORMANCE_RATINGS
)

User = get_user_model()


class SeattleAcademyRubricsTests(TestCase):
    """
    Automated test suite for Seattle Academy's official pedagogical evaluation rubrics:
    1. Student Performance & Bi-Weekly Monitoring Sheets (E, S, N, P) with Academic Interventions.
    2. Formative Assessment Design in Lesson Planning (5 criteria, 20 pts).
    3. Formative Assessment Practice in Lesson Implementation / Observation (4 criteria, 16 pts).
    4. Teachers' Exam/Test Construction, Analysis, Interpretation & Remediation (9 criteria, 36 pts).
    """

    def setUp(self):
        self.client = Client()
        self.school = School.objects.create(
            name="Seattle Academy",
            code="SEA_ACADEMY",
            calendar_preference="GREGORIAN"
        )

        # Admin user
        self.admin = User.objects.create_superuser(
            username="admin_seattle",
            email="admin@seattleacademy.edu.et",
            password="adminpassword123",
            role=UserRole.SCHOOL_ADMIN,
            school=self.school,
            first_name="Admin",
            last_name="Director"
        )

        # Teacher user
        self.teacher_user = User.objects.create_user(
            username="teacher_abebe",
            email="abebe@seattleacademy.edu.et",
            password="teacherpassword123",
            role=UserRole.TEACHER,
            school=self.school,
            first_name="Abebe",
            last_name="Bikila"
        )
        self.teacher_profile = TeacherProfile.objects.create(
            user=self.teacher_user,
            school=self.school,
            employee_id="EMP-001"
        )

        # Second teacher
        self.teacher_user2 = User.objects.create_user(
            username="teacher_tigist",
            email="tigist@seattleacademy.edu.et",
            password="teacherpassword123",
            role=UserRole.TEACHER,
            school=self.school,
            first_name="Tigist",
            last_name="Assefa"
        )
        self.teacher_profile2 = TeacherProfile.objects.create(
            user=self.teacher_user2,
            school=self.school,
            employee_id="EMP-002"
        )

        # Academic structure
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
            level=9,
            name="Grade 9"
        )
        self.stream = Stream.objects.create(
            school=self.school,
            name="General Stream",
            code="GEN"
        )
        self.section = Section.objects.create(
            school=self.school,
            grade=self.grade,
            stream=self.stream,
            name="A",
            capacity=40,
            is_active=True
        )
        self.subject = Subject.objects.create(
            school=self.school,
            grade=self.grade,
            stream=self.stream,
            name="Mathematics",
            code="MATH9"
        )

        # Enrolled students
        self.student_user1 = User.objects.create_user(
            username="student_dawit",
            email="dawit@seattle.edu.et",
            role=UserRole.STUDENT,
            school=self.school,
            first_name="Dawit",
            last_name="Haile"
        )
        self.student1 = StudentProfile.objects.create(
            user=self.student_user1,
            school=self.school,
            first_name="Dawit",
            last_name="Haile",
            gender="M",
            student_id="SEA-001",
            admission_number="ADM-001"
        )
        self.enr1 = StudentEnrollment.objects.create(
            school=self.school,
            student=self.student1,
            grade=self.grade,
            stream=self.stream,
            section=self.section,
            academic_year=self.academic_year,
            status=EnrollmentStatus.ACTIVE
        )

        self.student_user2 = User.objects.create_user(
            username="student_bethlehem",
            email="bethlehem@seattle.edu.et",
            role=UserRole.STUDENT,
            school=self.school,
            first_name="Bethlehem",
            last_name="Tadesse"
        )
        self.student2 = StudentProfile.objects.create(
            user=self.student_user2,
            school=self.school,
            first_name="Bethlehem",
            last_name="Tadesse",
            gender="F",
            student_id="SEA-002",
            admission_number="ADM-002"
        )
        self.enr2 = StudentEnrollment.objects.create(
            school=self.school,
            student=self.student2,
            grade=self.grade,
            stream=self.stream,
            section=self.section,
            academic_year=self.academic_year,
            status=EnrollmentStatus.ACTIVE
        )

    def test_rubric_definitions_and_scoring_scales(self):
        """Verify rubric definitions match Seattle Academy official descriptors and scale."""
        self.assertIn('LESSON_PLAN_DESIGN', ALL_TEACHER_RUBRICS)
        self.assertIn('LESSON_IMPLEMENTATION', ALL_TEACHER_RUBRICS)
        self.assertIn('EXAM_CONSTRUCTION', ALL_TEACHER_RUBRICS)

        # Form 1: Lesson Plan Design (5 criteria, 20 pts max)
        form1 = FORMATIVE_DESIGN_RUBRIC
        self.assertEqual(len(form1['criteria']), 5)
        self.assertEqual(form1['max_score'], 20)

        # Form 2: Classroom Observation (4 criteria, 16 pts max)
        form2 = FORMATIVE_PRACTICE_RUBRIC
        self.assertEqual(len(form2['criteria']), 4)
        self.assertEqual(form2['max_score'], 16)

        # Form 3: Exam Construction (9 criteria, 36 pts max)
        form3 = EXAM_EVALUATION_RUBRIC
        self.assertEqual(len(form3['criteria']), 9)
        self.assertEqual(form3['max_score'], 36)

        # Performance Level Boundaries
        self.assertEqual(calculate_rubric_performance_level(95.0), 'Excellent')
        self.assertEqual(calculate_rubric_performance_level(90.0), 'Excellent')
        self.assertEqual(calculate_rubric_performance_level(85.0), 'Proficient')
        self.assertEqual(calculate_rubric_performance_level(75.0), 'Proficient')
        self.assertEqual(calculate_rubric_performance_level(65.0), 'Needs Improvement')
        self.assertEqual(calculate_rubric_performance_level(60.0), 'Needs Improvement')
        self.assertEqual(calculate_rubric_performance_level(59.9), 'Poor')
        self.assertEqual(calculate_rubric_performance_level(40.0), 'Poor')

    def test_student_monitoring_sheet_creation_and_auto_population(self):
        """Verify teacher can create monitoring sheet and enrolled students are automatically loaded."""
        self.client.force_login(self.teacher_user)
        url = reverse('assessments:create_monitoring_sheet')
        response = self.client.post(url, {
            'section_id': self.section.id,
            'subject_id': self.subject.id,
            'date': '2026-10-31',
            'week_label': 'Week 1 & 2 Bi-Weekly',
            'notes': 'Initial baseline observation'
        })
        self.assertEqual(response.status_code, 302)

        sheet = StudentMonitoringSheet.objects.get(school=self.school, section=self.section, subject=self.subject)
        self.assertEqual(sheet.week_label, 'Week 1 & 2 Bi-Weekly')
        self.assertEqual(sheet.teacher, self.teacher_user)

        # Check entries created for both enrolled students
        entries = sheet.entries.all()
        self.assertEqual(entries.count(), 2)

    def test_student_monitoring_ratings_and_np_auto_intervention(self):
        """Verify rating submission flags N and P students for Academic Intervention per Seattle Academy rule."""
        sheet = StudentMonitoringSheet.objects.create(
            school=self.school,
            academic_year=self.academic_year,
            period=self.period,
            section=self.section,
            subject=self.subject,
            teacher=self.teacher_user,
            date=datetime.date(2026, 10, 31),
            week_label='Bi-Weekly Monitoring'
        )

        entry1 = StudentMonitoringEntry.objects.create(
            school=self.school,
            sheet=sheet,
            student=self.student1,
            overall_performance=PerformanceRating.EXCELLENT,
            attendance_punctuality=PerformanceRating.EXCELLENT,
            teacher_question_response=PerformanceRating.EXCELLENT,
            student_question_response=PerformanceRating.EXCELLENT,
            homework_activities=PerformanceRating.EXCELLENT,
            learning_progress=PerformanceRating.EXCELLENT
        )

        entry2 = StudentMonitoringEntry.objects.create(
            school=self.school,
            sheet=sheet,
            student=self.student2,
            overall_performance=PerformanceRating.NEEDS_IMPROVEMENT,
            attendance_punctuality=PerformanceRating.SATISFACTORY,
            teacher_question_response=PerformanceRating.NEEDS_IMPROVEMENT,
            student_question_response=PerformanceRating.POOR,
            homework_activities=PerformanceRating.NEEDS_IMPROVEMENT,
            learning_progress=PerformanceRating.NEEDS_IMPROVEMENT
        )

        # Test model save auto-flags entry2 for intervention because overall is 'N'
        self.assertFalse(entry1.intervention_needed)
        self.assertTrue(entry2.intervention_needed)
        self.assertEqual(sheet.flagged_intervention_count, 1)

    def test_quick_save_monitoring_entry_ajax(self):
        """Test seamless single-pill AJAX saving endpoint for live rating updates."""
        self.client.force_login(self.teacher_user)
        sheet = StudentMonitoringSheet.objects.create(
            school=self.school,
            academic_year=self.academic_year,
            period=self.period,
            section=self.section,
            subject=self.subject,
            teacher=self.teacher_user,
            date=datetime.date(2026, 10, 31)
        )
        entry = StudentMonitoringEntry.objects.create(
            school=self.school,
            sheet=sheet,
            student=self.student1,
            overall_performance=PerformanceRating.SATISFACTORY
        )

        url = reverse('assessments:quick_save_monitoring_entry')
        response = self.client.post(url, {
            'entry_id': entry.id,
            'field': 'overall_performance',
            'value': 'P'
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['success'])
        self.assertTrue(data['intervention_needed'])

        entry.refresh_from_db()
        self.assertEqual(entry.overall_performance, 'P')
        self.assertTrue(entry.intervention_needed)

    def test_create_intervention_from_monitoring_view(self):
        """Test prescribing Academic Intervention directly from flagged student monitoring entry."""
        self.client.force_login(self.teacher_user)
        sheet = StudentMonitoringSheet.objects.create(
            school=self.school,
            academic_year=self.academic_year,
            period=self.period,
            section=self.section,
            subject=self.subject,
            teacher=self.teacher_user,
            date=datetime.date(2026, 10, 31)
        )
        entry = StudentMonitoringEntry.objects.create(
            school=self.school,
            sheet=sheet,
            student=self.student2,
            overall_performance=PerformanceRating.POOR,
            intervention_needed=True
        )

        url = reverse('assessments:create_intervention_from_monitoring', kwargs={'entry_id': entry.id})

        # GET form
        resp_get = self.client.get(url)
        self.assertEqual(resp_get.status_code, 200)
        self.assertContains(resp_get, self.student2.full_name)

        # POST creation
        resp_post = self.client.post(url, {
            'intervention_type': InterventionType.TUTORIAL,
            'scheduled_date': '2026-11-05',
            'action_plan': 'Intensive tutorial sessions on linear equations and after-school problem sets.'
        })
        self.assertEqual(resp_post.status_code, 302)

        entry.refresh_from_db()
        self.assertIsNotNone(entry.intervention)
        self.assertEqual(entry.intervention.student, self.student2)
        self.assertEqual(entry.intervention.subject, self.subject)
        self.assertEqual(entry.intervention.intervention_type, InterventionType.TUTORIAL)
        self.assertEqual(entry.intervention.assigned_teacher, self.teacher_user)

    def test_print_official_monitoring_sheet_view(self):
        """Test rendering the official A4 printable Seattle Academy student monitoring sheet."""
        self.client.force_login(self.teacher_user)
        sheet = StudentMonitoringSheet.objects.create(
            school=self.school,
            academic_year=self.academic_year,
            period=self.period,
            section=self.section,
            subject=self.subject,
            teacher=self.teacher_user,
            date=datetime.date(2026, 10, 31),
            week_label="Bi-Weekly Performance Sheet"
        )
        StudentMonitoringEntry.objects.create(
            school=self.school,
            sheet=sheet,
            student=self.student1,
            overall_performance=PerformanceRating.EXCELLENT
        )

        url = reverse('assessments:print_official_monitoring_sheet', kwargs={'sheet_id': sheet.id})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "STUDENTS' PERFORMANCE MONITORING SHEET")
        self.assertContains(response, "Seattle Academy")
        self.assertContains(response, self.student1.full_name)

    def test_teacher_rubric_evaluation_scoring_and_levels(self):
        """Test conducting supervisory evaluations across all 3 Seattle Academy rubrics."""
        # 1. Form 1: Formative Assessment Design (Max 20, 5 criteria x 4 = 20 -> 100% Excellent)
        scores_design = {
            'alignment_with_learning_objectives': 4,
            'coverage_of_lower_order_thinking': 4,
            'coverage_of_higher_order_thinking': 4,
            'differentiation_of_cognitive_levels': 4,
            'variety_of_question_types': 4
        }
        eval_design = TeacherRubricEvaluation.objects.create(
            school=self.school,
            teacher=self.teacher_profile,
            evaluator=self.admin,
            rubric_type=RubricType.LESSON_PLAN_DESIGN,
            evaluation_date=datetime.date(2026, 10, 31),
            academic_year=self.academic_year,
            subject=self.subject,
            scores=scores_design
        )
        self.assertEqual(eval_design.total_score, 20)
        self.assertEqual(eval_design.max_score, 20)
        self.assertEqual(eval_design.percentage, Decimal('100.0'))
        self.assertEqual(eval_design.performance_level, 'Excellent')

        # 2. Form 2: Classroom Observation Practice (Max 16, 3+3+3+3 = 12 -> 75% Proficient)
        scores_practice = {
            'engagement_in_assessment': 3,
            'feedback_for_students_parents': 3,
            'use_of_data_monitoring_progress': 3,
            'use_of_data_informing_future_lessons': 3
        }
        eval_practice = TeacherRubricEvaluation.objects.create(
            school=self.school,
            teacher=self.teacher_profile,
            evaluator=self.admin,
            rubric_type=RubricType.LESSON_IMPLEMENTATION,
            evaluation_date=datetime.date(2026, 10, 31),
            academic_year=self.academic_year,
            subject=self.subject,
            scores=scores_practice
        )
        self.assertEqual(eval_practice.total_score, 12)
        self.assertEqual(eval_practice.max_score, 16)
        self.assertEqual(eval_practice.percentage, Decimal('75.0'))
        self.assertEqual(eval_practice.performance_level, 'Proficient')

        # 3. Form 3: Exam Construction (Max 36, 9 criteria with mixed scores: 2+3+3+3+3+3+3+2+2 = 24 -> 66.7% Needs Improvement)
        scores_exam = {
            'alignment_with_learning_objectives': 2,
            'variety_of_question_types': 3,
            'appropriate_difficulty_level': 3,
            'item_analysis': 3,
            'performance_analysis': 3,
            'feedback_to_students_parents': 3,
            'instructional_adjustments': 3,
            'remediation': 2,
            'data_driven_decision_making': 2
        } # sum = 24 / 36 = 66.67%
        eval_exam = TeacherRubricEvaluation.objects.create(
            school=self.school,
            teacher=self.teacher_profile2,
            evaluator=self.admin,
            rubric_type=RubricType.EXAM_CONSTRUCTION,
            evaluation_date=datetime.date(2026, 10, 31),
            academic_year=self.academic_year,
            subject=self.subject,
            scores=scores_exam
        )
        self.assertEqual(eval_exam.total_score, 24)
        self.assertEqual(eval_exam.max_score, 36)
        self.assertEqual(eval_exam.percentage, Decimal('66.67'))
        self.assertEqual(eval_exam.performance_level, 'Needs Improvement')

    def test_supervision_rubrics_views_and_permissions(self):
        """Test supervisory hub, appraisal creation view, detail view, and official report print view."""
        self.client.force_login(self.admin)

        # 1. Dashboard View
        dash_url = reverse('teachers:supervision_rubrics')
        resp_dash = self.client.get(dash_url)
        self.assertEqual(resp_dash.status_code, 200)
        self.assertContains(resp_dash, "Teacher Pedagogical Supervision")

        # 2. Appraisal Form GET & POST
        create_url = reverse('teachers:create_rubric_evaluation', kwargs={'rubric_type': 'LESSON_PLAN_DESIGN'})
        resp_form = self.client.get(create_url)
        self.assertEqual(resp_form.status_code, 200)
        self.assertContains(resp_form, "Formative Assessment Design")

        post_data = {
            'teacher_id': self.teacher_profile.id,
            'subject_id': self.subject.id,
            'section_id': self.section.id,
            'evaluation_date': '2026-10-31',
            'lesson_topic': 'Quadratic Formula Mastery',
            'score_alignment_with_learning_objectives': 4,
            'score_coverage_of_lower_order_thinking': 3,
            'score_coverage_of_higher_order_thinking': 4,
            'score_differentiation_of_cognitive_levels': 3,
            'score_variety_of_question_types': 4,
            'strengths': 'Great hands-on inquiry and clear rubrics.',
            'areas_for_improvement': 'Provide more scaffolded exercises for struggling students.',
            'action_plan': 'Attend the department differentiation workshop.',
            'evaluator_signature': 'Dr. Academic Director'
        }
        resp_post = self.client.post(create_url, post_data)
        self.assertEqual(resp_post.status_code, 302)

        created_eval = TeacherRubricEvaluation.objects.filter(teacher=self.teacher_profile, lesson_topic='Quadratic Formula Mastery').first()
        self.assertIsNotNone(created_eval)
        self.assertEqual(created_eval.total_score, 18) # 4+3+4+3+4 = 18 / 20 = 90.0%
        self.assertEqual(created_eval.percentage, Decimal('90.0'))
        self.assertEqual(created_eval.performance_level, 'Excellent')

        # 3. Detail View
        detail_url = reverse('teachers:rubric_evaluation_detail', kwargs={'pk': created_eval.id})
        resp_detail = self.client.get(detail_url)
        self.assertEqual(resp_detail.status_code, 200)
        self.assertContains(resp_detail, "Quadratic Formula Mastery")
        self.assertContains(resp_detail, "18")
        self.assertContains(resp_detail, "/ 20")

        # 4. Print Official Appraisal Report View
        print_url = reverse('teachers:print_official_rubric_evaluation', kwargs={'pk': created_eval.id})
        resp_print = self.client.get(print_url)
        self.assertEqual(resp_print.status_code, 200)
        self.assertContains(resp_print, "Official Supervisory Appraisal Report")
        self.assertContains(resp_print, self.teacher_user.get_full_name())
