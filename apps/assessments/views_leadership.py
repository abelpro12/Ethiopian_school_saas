import datetime
from decimal import Decimal
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Count, Avg, Q, Max, Min, F
from django.http import HttpResponse, JsonResponse

from apps.tenants.utils import get_school
from apps.accounts.models import User, UserRole
from apps.assessments.views import check_admin_access, get_active_term
from apps.academics.models import Grade, Section, Subject, AcademicPeriod, AcademicYear
from apps.assessments.models import (
    AcademicIntervention, InterventionType, InterventionStatus,
    StudentMonitoringSheet, StudentMonitoringEntry, PerformanceRating,
    StudentMark, AssessmentComponent, GradingScale
)
from apps.teachers.models import TeacherProfile, TeacherRubricEvaluation, RubricType
from apps.teachers.rubric_definitions import ALL_TEACHER_RUBRICS, calculate_rubric_performance_level
from apps.enrollment.models import StudentProfile, StudentEnrollment


@login_required
def academic_command_center(request):
    """
    Executive Academic Quality Assurance & Leadership Command Center.
    Directly answers the 4 fundamental school management questions:
    1. Which students are struggling academically right now? (Real-Time At-Risk Radar)
    2. What is the school doing to help those students? (Intervention & Action Pipeline)
    3. Are our teachers preparing and delivering quality education? (Pedagogical QA & Supervision Scorecard)
    4. Are our interventions and supervision actually improving performance? (Closed-Loop Impact Analysis)
    """
    school = get_school(request)
    if not school:
        messages.error(request, "No active school context found.")
        return redirect('dashboard')

    # Security check: Leadership and Admin roles
    user_role = getattr(request.user, 'role', None)
    is_leadership = request.user.is_superuser or user_role in [
        UserRole.SUPER_ADMIN, UserRole.SCHOOL_ADMIN, UserRole.PRINCIPAL, UserRole.HR_MANAGER
    ]
    if not is_leadership:
        messages.error(request, "Access restricted to Academic Leadership, Principals, and Directors.")
        return redirect('dashboard')

    ay, sem = get_active_term(request)
    grade_id = request.GET.get('grade_id')
    section_id = request.GET.get('section_id')
    period_id = request.GET.get('period_id')

    selected_period = sem
    if period_id:
        try:
            selected_period = AcademicPeriod.objects.get(id=period_id, school=school)
        except AcademicPeriod.DoesNotExist:
            selected_period = sem

    # Filter context options
    grades = Grade.objects.filter(school=school).order_by('level', 'stream_type')
    sections = Section.objects.filter(school=school).select_related('grade').order_by('grade__level', 'name')
    periods = AcademicPeriod.objects.filter(school=school).order_by('-start_date')
    if grade_id:
        sections = sections.filter(grade_id=grade_id)

    # Effective grading threshold
    scale = GradingScale.get_effective_scale(school)
    threshold = float(scale.below_average_threshold) if scale else 60.0

    # ==========================================================================
    # PILLAR 1: WHICH STUDENTS ARE STRUGGLING ACADEMICALLY RIGHT NOW?
    # ==========================================================================
    # 1A. Bi-Weekly Lesson Monitoring flags (N and P ratings)
    monitoring_entries_qs = StudentMonitoringEntry.objects.filter(
        school=school,
        sheet__academic_year=ay
    ).select_related('student', 'sheet', 'sheet__subject', 'sheet__section', 'sheet__teacher', 'intervention')

    if selected_period:
        monitoring_entries_qs = monitoring_entries_qs.filter(sheet__period=selected_period)
    if grade_id:
        monitoring_entries_qs = monitoring_entries_qs.filter(sheet__section__grade_id=grade_id)
    if section_id:
        monitoring_entries_qs = monitoring_entries_qs.filter(sheet__section_id=section_id)

    # Dimension breakdown counts
    flagged_entries = monitoring_entries_qs.filter(
        Q(overall_performance__in=[PerformanceRating.NEEDS_IMPROVEMENT, PerformanceRating.POOR]) |
        Q(intervention_needed=True)
    )

    attendance_concern_count = monitoring_entries_qs.filter(
        attendance_punctuality__in=[PerformanceRating.NEEDS_IMPROVEMENT, PerformanceRating.POOR]
    ).values('student_id').distinct().count()

    homework_concern_count = monitoring_entries_qs.filter(
        homework_activities__in=[PerformanceRating.NEEDS_IMPROVEMENT, PerformanceRating.POOR]
    ).values('student_id').distinct().count()

    participation_concern_count = monitoring_entries_qs.filter(
        Q(teacher_question_response__in=[PerformanceRating.NEEDS_IMPROVEMENT, PerformanceRating.POOR]) |
        Q(student_question_response__in=[PerformanceRating.NEEDS_IMPROVEMENT, PerformanceRating.POOR])
    ).values('student_id').distinct().count()

    progress_concern_count = monitoring_entries_qs.filter(
        learning_progress__in=[PerformanceRating.NEEDS_IMPROVEMENT, PerformanceRating.POOR]
    ).values('student_id').distinct().count()

    # 1B. Continuous Assessment low marks (< threshold)
    low_marks_qs = StudentMark.objects.filter(
        school=school,
        mark_value__lt=Decimal(str(threshold))
    ).select_related('enrollment', 'enrollment__student', 'enrollment__grade', 'enrollment__section', 'assessment_component', 'assessment_component__subject', 'assessment_component__period')

    if ay:
        low_marks_qs = low_marks_qs.filter(assessment_component__academic_year=ay)
    if selected_period:
        low_marks_qs = low_marks_qs.filter(assessment_component__period=selected_period)
    if grade_id:
        low_marks_qs = low_marks_qs.filter(enrollment__grade_id=grade_id)
    if section_id:
        low_marks_qs = low_marks_qs.filter(enrollment__section_id=section_id)

    # 1C. Build Student-Centric Risk Map
    student_risk_map = {}

    for entry in flagged_entries:
        sid = entry.student_id
        # Check if the student has already recovered in this subject on a newer sheet
        latest_subj_entry = StudentMonitoringEntry.objects.filter(
            school=school,
            student_id=sid,
            sheet__subject_id=entry.sheet.subject_id,
            sheet__academic_year=ay
        ).order_by('-sheet__date', '-sheet__created_at', '-id').first()

        if latest_subj_entry and latest_subj_entry.id != entry.id and latest_subj_entry.overall_performance in [PerformanceRating.EXCELLENT, PerformanceRating.SATISFACTORY]:
            # This student has already recovered to S or E in this subject
            continue

        if sid not in student_risk_map:
            # find active enrollment
            enrollment = StudentEnrollment.objects.filter(
                student=entry.student,
                school=school,
                status='ACTIVE'
            ).select_related('grade', 'section').first()

            has_intervention = bool(
                entry.intervention_id or
                entry.student.academic_interventions.filter(
                    status__in=[InterventionStatus.IDENTIFIED, InterventionStatus.IN_PROGRESS, InterventionStatus.RESOLVED]
                ).exists()
            )

            student_risk_map[sid] = {
                'student': entry.student,
                'enrollment': enrollment,
                'np_count': 0,
                'low_marks_count': 0,
                'subjects': set(),
                'concerns': set(),
                'has_active_intervention': has_intervention,
                'latest_entry_id': entry.id,
                'entry_list': []
            }
        
        student_risk_map[sid]['np_count'] += 1
        student_risk_map[sid]['subjects'].add(entry.sheet.subject.code or entry.sheet.subject.name)
        student_risk_map[sid]['entry_list'].append(entry)

        # Detect specific dimensions
        if entry.attendance_punctuality in ['N', 'P']:
            student_risk_map[sid]['concerns'].add('Attendance / Punctuality')
        if entry.homework_activities in ['N', 'P']:
            student_risk_map[sid]['concerns'].add('Homework / Tasks')
        if entry.teacher_question_response in ['N', 'P'] or entry.student_question_response in ['N', 'P']:
            student_risk_map[sid]['concerns'].add('Class Participation')
        if entry.learning_progress in ['N', 'P']:
            student_risk_map[sid]['concerns'].add('Grasp of Lesson Material')

    for mark in low_marks_qs:
        student = mark.enrollment.student
        sid = student.id
        if sid not in student_risk_map:
            student_risk_map[sid] = {
                'student': student,
                'enrollment': mark.enrollment,
                'np_count': 0,
                'low_marks_count': 0,
                'subjects': set(),
                'concerns': set(),
                'has_active_intervention': student.academic_interventions.filter(
                    status__in=[InterventionStatus.IDENTIFIED, InterventionStatus.IN_PROGRESS]
                ).exists(),
                'latest_entry_id': None,
                'entry_list': []
            }
        student_risk_map[sid]['low_marks_count'] += 1
        subj_name = mark.assessment_component.subject.code if mark.assessment_component and mark.assessment_component.subject else "Exam"
        student_risk_map[sid]['subjects'].add(subj_name)
        student_risk_map[sid]['concerns'].add(f'Low Exam/Assessment Mark ({float(mark.mark_value):.1f}%)')

    # Convert to sorted list
    at_risk_students = []
    for sid, data in student_risk_map.items():
        total_flags = data['np_count'] + data['low_marks_count']
        data['total_flags'] = total_flags
        data['risk_level'] = 'HIGH' if total_flags >= 3 else 'MODERATE'
        data['subjects_str'] = ", ".join(sorted(list(data['subjects'])))
        data['concerns_list'] = sorted(list(data['concerns']))
        at_risk_students.append(data)

    at_risk_students.sort(key=lambda x: x['total_flags'], reverse=True)
    total_at_risk_count = len(at_risk_students)
    high_risk_count = sum(1 for s in at_risk_students if s['risk_level'] == 'HIGH')

    # ==========================================================================
    # PILLAR 2: WHAT IS THE SCHOOL DOING TO HELP THOSE STUDENTS?
    # ==========================================================================
    interventions_qs = AcademicIntervention.objects.filter(school=school).select_related(
        'student', 'subject', 'assigned_teacher', 'period'
    )
    if ay:
        interventions_qs = interventions_qs.filter(academic_year=ay)
    if selected_period:
        interventions_qs = interventions_qs.filter(period=selected_period)
    if grade_id:
        interventions_qs = interventions_qs.filter(enrollment__grade_id=grade_id)
    if section_id:
        interventions_qs = interventions_qs.filter(enrollment__section_id=section_id)

    total_interventions = interventions_qs.count()
    active_interventions = interventions_qs.filter(
        status__in=[InterventionStatus.IDENTIFIED, InterventionStatus.IN_PROGRESS]
    )
    active_interventions_count = active_interventions.count()
    resolved_interventions_count = interventions_qs.filter(status=InterventionStatus.RESOLVED).count()

    # Unaddressed At-Risk Alert (Students flagged with N/P or low mark who have NO active intervention)
    unaddressed_students = [s for s in at_risk_students if not s['has_active_intervention']]
    unaddressed_count = len(unaddressed_students)

    # Action types breakdown
    action_type_stats = interventions_qs.values('intervention_type').annotate(count=Count('id')).order_by('-count')
    action_type_breakdown = []
    for item in action_type_stats:
        itype = item['intervention_type']
        label = dict(InterventionType.choices).get(itype, itype)
        action_type_breakdown.append({
            'type': itype,
            'label': label,
            'count': item['count']
        })

    # Parent notification metrics
    parents_notified_count = interventions_qs.filter(parent_notified=True).count()
    parent_notify_rate = round((parents_notified_count / total_interventions * 100), 1) if total_interventions > 0 else 0

    # ==========================================================================
    # PILLAR 3: ARE OUR TEACHERS PREPARING AND DELIVERING QUALITY EDUCATION?
    # ==========================================================================
    total_teachers = TeacherProfile.objects.filter(school=school, user__is_active=True).exclude(employment_status='INACTIVE').count()

    rubric_evals_qs = TeacherRubricEvaluation.objects.filter(school=school).select_related(
        'teacher', 'teacher__user', 'evaluator', 'subject', 'section'
    )
    if ay:
        rubric_evals_qs = rubric_evals_qs.filter(academic_year=ay)

    total_evaluations_conducted = rubric_evals_qs.count()
    evaluated_teacher_ids = set(rubric_evals_qs.order_by().values_list('teacher_id', flat=True))
    evaluated_teachers_count = len(evaluated_teacher_ids)
    pending_supervision_count = max(0, total_teachers - evaluated_teachers_count)
    supervision_coverage_pct = min(100.0, round((evaluated_teachers_count / total_teachers * 100), 1)) if total_teachers > 0 else 0

    # Average scores by Seattle Academy Rubric Type
    # 1. Lesson Planning (max 20)
    lp_evals = rubric_evals_qs.filter(rubric_type=RubricType.LESSON_PLAN_DESIGN)
    lp_avg_score = lp_evals.aggregate(avg=Avg('total_score'))['avg'] or 0.0
    lp_avg_pct = lp_evals.aggregate(avg=Avg('percentage'))['avg'] or 0.0

    # 2. Classroom Implementation / Observation (max 16)
    impl_evals = rubric_evals_qs.filter(rubric_type=RubricType.LESSON_IMPLEMENTATION)
    impl_avg_score = impl_evals.aggregate(avg=Avg('total_score'))['avg'] or 0.0
    impl_avg_pct = impl_evals.aggregate(avg=Avg('percentage'))['avg'] or 0.0

    # 3. Exam Construction & Item Remediation (max 36)
    exam_evals = rubric_evals_qs.filter(rubric_type=RubricType.EXAM_CONSTRUCTION)
    exam_avg_score = exam_evals.aggregate(avg=Avg('total_score'))['avg'] or 0.0
    exam_avg_pct = exam_evals.aggregate(avg=Avg('percentage'))['avg'] or 0.0

    # Overall School-wide Pedagogical Quality Index
    overall_qa_pct = rubric_evals_qs.aggregate(avg=Avg('percentage'))['avg'] or 0.0
    overall_qa_level = calculate_rubric_performance_level(float(overall_qa_pct))

    # Teacher Performance Level Distribution
    level_counts = {
        'excellent': rubric_evals_qs.filter(performance_level='Excellent').count(),
        'proficient': rubric_evals_qs.filter(performance_level='Proficient').count(),
        'needs_improvement': rubric_evals_qs.filter(performance_level='Needs Improvement').count(),
        'poor': rubric_evals_qs.filter(performance_level='Poor').count(),
    }

    # Recent teacher appraisals
    recent_teacher_evals = rubric_evals_qs[:10]

    # ==========================================================================
    # PILLAR 4: ARE OUR INTERVENTIONS & SUPERVISION IMPROVING PERFORMANCE?
    # ==========================================================================
    # 4A. Student Score Recovery (Interventions with follow-up retest scores)
    interventions_with_outcomes = interventions_qs.filter(
        follow_up_score__isnull=False,
        trigger_score__isnull=False
    )
    outcome_count = interventions_with_outcomes.count()
    improved_count = 0
    total_delta = Decimal('0.0')

    for item in interventions_with_outcomes:
        delta = item.follow_up_score - item.trigger_score
        total_delta += delta
        if delta > 0 or item.follow_up_score >= Decimal(str(threshold)):
            improved_count += 1

    avg_score_gain = round(float(total_delta / outcome_count), 1) if outcome_count > 0 else 0.0
    retest_recovery_rate = round((improved_count / outcome_count * 100), 1) if outcome_count > 0 else 0.0

    # 4B. Monitoring Rating Recovery (Students flagged N/P who later achieved S or E)
    # We examine students who had an N or P in a subject and check their latest entry in that same subject
    monitored_recovery_count = 0
    monitored_total_checked = 0

    students_with_np = flagged_entries.values('student_id', 'sheet__subject_id').distinct()
    for item in students_with_np:
        s_id = item['student_id']
        sub_id = item['sheet__subject_id']
        latest_entry = StudentMonitoringEntry.objects.filter(
            school=school,
            student_id=s_id,
            sheet__subject_id=sub_id,
            sheet__academic_year=ay
        ).order_by('-sheet__date', '-sheet__created_at', '-id').first()

        if latest_entry:
            monitored_total_checked += 1
            if latest_entry.overall_performance in [PerformanceRating.EXCELLENT, PerformanceRating.SATISFACTORY]:
                monitored_recovery_count += 1

    monitoring_recovery_rate = round(
        (monitored_recovery_count / monitored_total_checked * 100), 1
    ) if monitored_total_checked > 0 else (100.0 if total_at_risk_count == 0 else 0.0)

    # 4C. Combined Student Success Recovery Metric
    effective_recovery_rate = monitoring_recovery_rate if monitored_total_checked > 0 else retest_recovery_rate

    # 4D. Executive Academic Health Index (Composite 0-100)
    # Blends:
    # 1. Student Academic Stability (percentage not at-risk) - 30% weight
    # 2. Intervention Coverage (percentage of at-risk students with action plans) - 25% weight
    # 3. Teacher Instructional Quality QA Index - 25% weight
    # 4. Student Recovery Rate - 20% weight
    total_active_students = StudentEnrollment.objects.filter(
        school=school,
        academic_year=ay,
        status='ACTIVE'
    ).count() if ay else 1
    if total_active_students == 0:
        total_active_students = 1

    stability_pct = max(0.0, 100.0 - ((total_at_risk_count / total_active_students) * 100))
    action_coverage_pct = round(((total_at_risk_count - unaddressed_count) / total_at_risk_count * 100), 1) if total_at_risk_count > 0 else 100.0

    if total_evaluations_conducted > 0:
        academic_health_index = round(
            (stability_pct * 0.30) +
            (action_coverage_pct * 0.25) +
            (float(overall_qa_pct) * 0.25) +
            (effective_recovery_rate * 0.20),
            1
        )
    else:
        academic_health_index = round(
            (stability_pct * 0.40) +
            (action_coverage_pct * 0.35) +
            (effective_recovery_rate * 0.25),
            1
        )

    context = {
        'school': school,
        'ay': ay,
        'sem': sem,
        'selected_period': selected_period,
        'grades': grades,
        'sections': sections,
        'periods': periods,
        'selected_grade_id': grade_id,
        'selected_section_id': section_id,
        'selected_period_id': period_id,
        'threshold': threshold,

        # Pillar 1
        'at_risk_students': at_risk_students[:50],
        'total_at_risk_count': total_at_risk_count,
        'high_risk_count': high_risk_count,
        'attendance_concern_count': attendance_concern_count,
        'homework_concern_count': homework_concern_count,
        'participation_concern_count': participation_concern_count,
        'progress_concern_count': progress_concern_count,

        # Pillar 2
        'total_interventions': total_interventions,
        'active_interventions_count': active_interventions_count,
        'resolved_interventions_count': resolved_interventions_count,
        'unaddressed_students': unaddressed_students[:20],
        'unaddressed_count': unaddressed_count,
        'action_type_breakdown': action_type_breakdown,
        'parents_notified_count': parents_notified_count,
        'parent_notify_rate': parent_notify_rate,

        # Pillar 3
        'total_teachers': total_teachers,
        'evaluated_teachers_count': evaluated_teachers_count,
        'pending_supervision_count': pending_supervision_count,
        'supervision_coverage_pct': supervision_coverage_pct,
        'total_evaluations_conducted': total_evaluations_conducted,
        'lp_avg_score': round(float(lp_avg_score), 1),
        'lp_avg_pct': round(float(lp_avg_pct), 1),
        'impl_avg_score': round(float(impl_avg_score), 1),
        'impl_avg_pct': round(float(impl_avg_pct), 1),
        'exam_avg_score': round(float(exam_avg_score), 1),
        'exam_avg_pct': round(float(exam_avg_pct), 1),
        'overall_qa_pct': round(float(overall_qa_pct), 1),
        'overall_qa_level': overall_qa_level,
        'level_counts': level_counts,
        'recent_teacher_evals': recent_teacher_evals,

        # Pillar 4
        'effective_recovery_rate': effective_recovery_rate,
        'monitored_recovery_count': monitored_recovery_count,
        'monitored_total_checked': monitored_total_checked,
        'avg_score_gain': avg_score_gain,
        'academic_health_index': academic_health_index,
        'stability_pct': round(stability_pct, 1),
        'action_coverage_pct': action_coverage_pct,
    }

    return render(request, 'assessments/academic_command_center.html', context)
