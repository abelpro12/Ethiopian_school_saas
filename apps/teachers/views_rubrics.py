import datetime
from decimal import Decimal
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse, HttpResponse
from django.db.models import Avg, Count, Q

from apps.tenants.utils import get_school
from apps.accounts.models import User, UserRole
from apps.academics.models import Grade, Section, Subject, AcademicYear, AcademicPeriod
from apps.teachers.models import TeacherProfile, TeacherRubricEvaluation, RubricType, Department
from apps.assessments.views import get_active_term
from apps.audit.services import AuditService
from apps.teachers.rubric_definitions import (
    ALL_TEACHER_RUBRICS, FORMATIVE_DESIGN_RUBRIC,
    FORMATIVE_PRACTICE_RUBRIC, EXAM_EVALUATION_RUBRIC,
    calculate_rubric_performance_level
)


@login_required
def supervision_rubrics_dashboard(request):
    """
    Seattle Academy Teacher Pedagogical Supervision & Quality Assurance Hub.
    Manages supervisory evaluations across:
    - Formative Assessment Design in Lesson Planning
    - Formative Assessment Practice in Classroom Observation
    - Exam/Test Construction, Analysis & Remediation
    """
    school = get_school(request)
    ay, sem = get_active_term(request)
    user = request.user

    is_admin = user.role in [
        UserRole.SUPER_ADMIN, UserRole.SCHOOL_ADMIN, UserRole.PRINCIPAL, UserRole.HR_MANAGER
    ]
    is_teacher = user.role == UserRole.TEACHER

    # Query evaluations
    eval_qs = TeacherRubricEvaluation.objects.filter(school=school).select_related(
        'teacher', 'teacher__user', 'evaluator', 'subject', 'section', 'academic_year'
    )

    if is_teacher and not is_admin:
        # Teachers only see evaluations of themselves
        eval_qs = eval_qs.filter(teacher__user=user)

    rubric_filter = request.GET.get('rubric_type')
    teacher_filter = request.GET.get('teacher_id')
    perf_filter = request.GET.get('performance_level')

    if rubric_filter:
        eval_qs = eval_qs.filter(rubric_type=rubric_filter)
    if teacher_filter and is_admin:
        eval_qs = eval_qs.filter(teacher_id=teacher_filter)
    if perf_filter:
        eval_qs = eval_qs.filter(performance_level__iexact=perf_filter)

    evaluations = eval_qs.order_by('-evaluation_date', '-created_at')[:60]

    # Metrics
    total_evals = eval_qs.count()
    avg_score = eval_qs.aggregate(Avg('percentage'))['percentage__avg'] or 0.0
    excellent_count = eval_qs.filter(percentage__gte=90.0).count()
    support_needed_count = eval_qs.filter(percentage__lt=75.0).count()

    teachers = TeacherProfile.objects.filter(school=school).select_related('user').order_by('user__first_name')
    departments = Department.objects.filter(school=school).order_by('name')

    rubric_cards = [
        {
            'type': 'LESSON_PLAN_DESIGN',
            'title': 'Formative Assessment Design',
            'subtitle': 'Lesson Planning Evaluation',
            'criteria_count': len(FORMATIVE_DESIGN_RUBRIC['criteria']),
            'max_score': FORMATIVE_DESIGN_RUBRIC['max_score'],
            'icon': 'fa-solid fa-file-pen',
            'color': 'indigo',
            'badge': '5 Criteria • 20 Pts',
            'eval_count': eval_qs.filter(rubric_type='LESSON_PLAN_DESIGN').count(),
        },
        {
            'type': 'LESSON_IMPLEMENTATION',
            'title': 'Formative Assessment Practice',
            'subtitle': 'Classroom Observation Rubric',
            'criteria_count': len(FORMATIVE_PRACTICE_RUBRIC['criteria']),
            'max_score': FORMATIVE_PRACTICE_RUBRIC['max_score'],
            'icon': 'fa-solid fa-person-chalkboard',
            'color': 'emerald',
            'badge': '4 Criteria • 16 Pts',
            'eval_count': eval_qs.filter(rubric_type='LESSON_IMPLEMENTATION').count(),
        },
        {
            'type': 'EXAM_CONSTRUCTION',
            'title': 'Exam/Test Construction & Analysis',
            'subtitle': 'Item Analysis & Remediation',
            'criteria_count': len(EXAM_EVALUATION_RUBRIC['criteria']),
            'max_score': EXAM_EVALUATION_RUBRIC['max_score'],
            'icon': 'fa-solid fa-chart-line',
            'color': 'purple',
            'badge': '9 Criteria • 36 Pts',
            'eval_count': eval_qs.filter(rubric_type='EXAM_CONSTRUCTION').count(),
        },
    ]

    context = {
        'school': school,
        'active_year': ay,
        'evaluations': evaluations,
        'total_evals': total_evals,
        'avg_score': round(float(avg_score), 1),
        'excellent_count': excellent_count,
        'support_needed_count': support_needed_count,
        'teachers': teachers,
        'departments': departments,
        'rubric_cards': rubric_cards,
        'selected_rubric': rubric_filter,
        'selected_teacher_id': int(teacher_filter) if teacher_filter else None,
        'selected_perf': perf_filter,
        'is_admin': is_admin,
        'is_teacher': is_teacher,
    }
    return render(request, 'teachers/supervision_rubrics_dashboard.html', context)


@login_required
def create_rubric_evaluation(request, rubric_type):
    """
    Interactive form to evaluate a teacher against one of Seattle Academy's official rubrics:
    - LESSON_PLAN_DESIGN (5 criteria)
    - LESSON_IMPLEMENTATION (4 criteria)
    - EXAM_CONSTRUCTION (9 criteria)
    """
    school = get_school(request)
    ay, sem = get_active_term(request)
    user = request.user

    is_admin = user.role in [
        UserRole.SUPER_ADMIN, UserRole.SCHOOL_ADMIN, UserRole.PRINCIPAL, UserRole.HR_MANAGER
    ]
    if not is_admin:
        messages.error(request, "Only school supervisors, academic directors, and administrators can conduct evaluations.")
        return redirect('teachers:supervision_rubrics')

    rubric_def = ALL_TEACHER_RUBRICS.get(rubric_type)
    if not rubric_def:
        messages.error(request, "Invalid rubric evaluation type.")
        return redirect('teachers:supervision_rubrics')

    teachers = TeacherProfile.objects.filter(school=school).select_related('user').order_by('user__first_name', 'user__last_name')
    subjects = Subject.objects.filter(school=school).order_by('name')
    sections = Section.objects.filter(school=school, is_active=True).select_related('grade').order_by('grade__name', 'name')

    if request.method == 'POST':
        teacher_id = request.POST.get('teacher_id')
        subject_id = request.POST.get('subject_id')
        section_id = request.POST.get('section_id')
        eval_date_str = request.POST.get('evaluation_date') or str(datetime.date.today())
        lesson_topic = request.POST.get('lesson_topic', '').strip()
        strengths = request.POST.get('strengths', '').strip()
        areas_for_improvement = request.POST.get('areas_for_improvement', '').strip()
        action_plan = request.POST.get('action_plan', '').strip()
        signature = request.POST.get('evaluator_signature') or user.get_full_name() or user.username

        try:
            teacher = TeacherProfile.objects.get(id=teacher_id, school=school)
            subj = Subject.objects.filter(id=subject_id, school=school).first() if subject_id else None
            sec = Section.objects.filter(id=section_id, school=school).first() if section_id else None
            eval_date = datetime.datetime.strptime(eval_date_str, '%Y-%m-%d').date()

            # Collect scores from POST
            scores_dict = {}
            for criterion in rubric_def['criteria']:
                k = criterion['key']
                val = request.POST.get(f"score_{k}")
                if val:
                    scores_dict[k] = int(val)

            evaluation = TeacherRubricEvaluation(
                school=school,
                teacher=teacher,
                evaluator=user,
                rubric_type=rubric_type,
                evaluation_date=eval_date,
                academic_year=ay,
                subject=subj,
                section=sec,
                lesson_topic=lesson_topic,
                scores=scores_dict,
                strengths=strengths,
                areas_for_improvement=areas_for_improvement,
                action_plan=action_plan,
                evaluator_signature=signature
            )
            evaluation.save()

            AuditService.log_action(
                school=school,
                user=user,
                action="CONDUCT_TEACHER_RUBRIC_EVALUATION",
                object_type="TeacherRubricEvaluation",
                object_id=str(evaluation.id),
                details={
                    "teacher": teacher.user.get_full_name(),
                    "rubric": rubric_type,
                    "score": f"{evaluation.total_score}/{evaluation.max_score} ({evaluation.percentage}%)",
                    "level": evaluation.performance_level
                }
            )

            messages.success(
                request,
                f"Pedagogical evaluation saved for {teacher.user.get_full_name()}! Score: {evaluation.total_score}/{evaluation.max_score} ({evaluation.percentage}% - {evaluation.performance_level})."
            )
            return redirect('teachers:rubric_evaluation_detail', pk=evaluation.id)

        except Exception as e:
            messages.error(request, f"Error saving evaluation: {e}")

    preselected_teacher_id = request.GET.get('teacher_id')

    context = {
        'school': school,
        'rubric_type': rubric_type,
        'rubric_def': rubric_def,
        'teachers': teachers,
        'subjects': subjects,
        'sections': sections,
        'preselected_teacher_id': int(preselected_teacher_id) if preselected_teacher_id else None,
        'default_date': str(datetime.date.today()),
        'evaluator_name': user.get_full_name() or user.username,
    }
    return render(request, 'teachers/rubric_evaluation_form.html', context)


@login_required
def rubric_evaluation_detail(request, pk):
    """Displays detailed breakdown of a completed pedagogical evaluation."""
    school = get_school(request)
    evaluation = get_object_or_404(
        TeacherRubricEvaluation.objects.select_related(
            'teacher', 'teacher__user', 'evaluator', 'subject', 'section', 'academic_year'
        ),
        pk=pk,
        school=school
    )

    is_admin = request.user.role in [
        UserRole.SUPER_ADMIN, UserRole.SCHOOL_ADMIN, UserRole.PRINCIPAL, UserRole.HR_MANAGER
    ]
    if request.user != evaluation.teacher.user and not is_admin:
        messages.error(request, "Permission denied.")
        return redirect('teachers:supervision_rubrics')

    rubric_def = ALL_TEACHER_RUBRICS.get(evaluation.rubric_type, {})

    # Build detailed rows with criteria, score, selected level title, and descriptor text
    criteria_rows = []
    for crit in rubric_def.get('criteria', []):
        score_val = evaluation.scores.get(crit['key'])
        score_str = str(score_val) if score_val is not None else None
        level_info = crit['levels'].get(score_str) if score_str else None
        criteria_rows.append({
            'name': crit['name'],
            'score': score_val or 0,
            'level_title': level_info['title'] if level_info else 'Not Evaluated',
            'description': level_info['text'] if level_info else 'No rating recorded.',
        })

    context = {
        'school': school,
        'evaluation': evaluation,
        'rubric_def': rubric_def,
        'criteria_rows': criteria_rows,
        'is_admin': is_admin,
    }
    return render(request, 'teachers/rubric_evaluation_detail.html', context)


@login_required
def print_official_rubric_evaluation(request, pk):
    """
    Renders official printable supervisory evaluation report matching Seattle Academy's format.
    Ready for printing on A4 or exporting as clean PDF for teacher HR files.
    """
    school = get_school(request)
    evaluation = get_object_or_404(
        TeacherRubricEvaluation.objects.select_related(
            'teacher', 'teacher__user', 'evaluator', 'subject', 'section', 'academic_year'
        ),
        pk=pk,
        school=school
    )

    rubric_def = ALL_TEACHER_RUBRICS.get(evaluation.rubric_type, {})

    criteria_rows = []
    for crit in rubric_def.get('criteria', []):
        score_val = evaluation.scores.get(crit['key'])
        score_str = str(score_val) if score_val is not None else None
        level_info = crit['levels'].get(score_str) if score_str else None
        criteria_rows.append({
            'name': crit['name'],
            'score': score_val or 0,
            'level_title': level_info['title'] if level_info else 'Not Evaluated',
            'description': level_info['text'] if level_info else 'No rating recorded.',
        })

    context = {
        'school': school,
        'evaluation': evaluation,
        'rubric_def': rubric_def,
        'criteria_rows': criteria_rows,
        'evaluation_date_display': evaluation.evaluation_date.strftime('%B %d, %Y') if evaluation.evaluation_date else '',
        'teacher_name': evaluation.teacher.user.get_full_name() or evaluation.teacher.user.username,
        'evaluator_name': evaluation.evaluator.get_full_name() if evaluation.evaluator else (evaluation.evaluator_signature or 'Academic Supervisor'),
    }
    return render(request, 'teachers/print_official_rubric_evaluation.html', context)
