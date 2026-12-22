import os
import json
import logging
from apps.communication.bulk_jobs import start_job
from apps.communication.models import BulkMessageJob
from django.conf import settings
from django.urls import reverse
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.db.models import Q
from django.views.decorators.http import require_POST

logger = logging.getLogger(__name__)

from apps.accounts.models import UserRole
from apps.academics.models import Grade, Section, Subject, AcademicPeriod
from apps.assessments.models import AssessmentComponent
from apps.assessments.views import get_school, get_active_term
from apps.communication.models import SMSTemplate, SMSTemplateType, ExamResultSMSLog, ReportCardSMSLog
from apps.communication.services import (
    ExamResultSMSService,
    ReportCardSMSService,
    TestAllSubjectsSMSService,
    ensure_default_sms_templates,
)
from apps.teachers.models import TeacherAssignment
from apps.notifications.services import NotificationService


def check_can_dispatch_sms(user, section=None, subject=None, school=None):
    """
    Checks if user is authorized to dispatch SMS for the given class/subject.
    Admins/Principals/Registrars have global permissions; teachers can dispatch for assigned classes.
    """
    if user.is_superuser or user.role in [UserRole.SUPER_ADMIN, UserRole.SCHOOL_ADMIN, UserRole.PRINCIPAL, UserRole.REGISTRAR]:
        return True
    if user.role == UserRole.TEACHER:
        if not section or not subject or not school:
            return True  # Allow accessing dashboard, per-action checks will validate
        return TeacherAssignment.objects.filter(
            school=school, teacher__user=user, section=section, subject=subject
        ).exists()
    return False


@login_required
def exam_results_sms_dashboard(request):
    """
    Dedicated Exam & Test Results SMS Dispatcher Center.
    Allows administrators and teachers to select any test/assessment (e.g. Test 1, Midterm Exam),
    review student scores and parent contact details, preview bilingual SMS messages, and
    dispatch with one click.
    """
    school = get_school(request)
    if not school:
        messages.error(request, "School context required.")
        return redirect('index')

    if not check_can_dispatch_sms(request.user):
        messages.error(request, "Unauthorized access to SMS Results Center.")
        return redirect('assessments:mark_entry')

    ensure_default_sms_templates(school)
    ay, sem = get_active_term(request)

    # Filter parameters
    grade_id = request.GET.get('grade_id') or ''
    section_id = request.GET.get('section_id') or ''
    subject_id = request.GET.get('subject_id') or ''
    component_id = request.GET.get('component_id') or ''

    # Teacher assignment restrictions
    teacher_assignments = None
    if request.user.role == UserRole.TEACHER:
        teacher_assignments = TeacherAssignment.objects.filter(
            school=school, teacher__user=request.user
        ).select_related('section__grade', 'subject')

    # Available Grades
    grades = Grade.objects.filter(school=school).order_by('level', 'name')
    if teacher_assignments:
        assigned_grade_ids = teacher_assignments.values_list('section__grade_id', flat=True).distinct()
        grades = grades.filter(id__in=assigned_grade_ids)

    # Available Sections
    sections = Section.objects.filter(school=school).select_related('grade').order_by('grade__level', 'name')
    if grade_id:
        sections = sections.filter(grade_id=grade_id)
    if teacher_assignments:
        assigned_section_ids = teacher_assignments.values_list('section_id', flat=True).distinct()
        sections = sections.filter(id__in=assigned_section_ids)

    # Available Subjects
    subjects = Subject.objects.filter(school=school).order_by('name')
    if grade_id:
        subjects = subjects.filter(Q(grade_id=grade_id) | Q(grade__isnull=True))
    if teacher_assignments:
        assigned_subj_ids = teacher_assignments.values_list('subject_id', flat=True).distinct()
        subjects = subjects.filter(id__in=assigned_subj_ids)

    # Available Assessment Components (e.g. Test 1, Midterm Exam, Quiz 1, Final Exam)
    components_qs = AssessmentComponent.objects.filter(school=school)
    if ay:
        components_qs = components_qs.filter(academic_year=ay)
    if sem:
        components_qs = components_qs.filter(period=sem)
    if subject_id:
        components_qs = components_qs.filter(subject_id=subject_id)
    elif grade_id:
        components_qs = components_qs.filter(subject__grade_id=grade_id)

    components = components_qs.select_related('subject__grade').order_by('subject__name', 'name')

    selected_component = None
    selected_section = None
    selected_subject = None
    recipients = []
    stats = {
        'total_students': 0,
        'with_marks': 0,
        'with_phone': 0,
        'already_sent': 0,
    }

    if component_id:
        selected_component = components_qs.filter(id=component_id).select_related('subject', 'period').first()
        if selected_component:
            selected_subject = selected_component.subject
            if not subject_id and selected_subject:
                subject_id = str(selected_subject.id)

    if section_id:
        selected_section = sections.filter(id=section_id).first()

    # If component is chosen, prepare data
    if selected_component:
        recipients = ExamResultSMSService.get_component_results_for_dispatch(
            school=school,
            component=selected_component,
            section=selected_section
        )
        stats['total_students'] = len(recipients)
        stats['with_marks'] = sum(1 for r in recipients if r['has_mark'])
        stats['with_phone'] = sum(1 for r in recipients if r['has_phone'])
        stats['already_sent'] = sum(1 for r in recipients if r['already_sent'])

    # Default template preview
    template = SMSTemplate.objects.filter(school=school, template_type=SMSTemplateType.EXAM_RESULT, is_active=True).first()
    template_body_en = template.body_en if template else "Dear Parent, {student_name} scored {score}/{max_score} ({percentage}%) in {subject_name} ({test_name}) at {school_name}. Grade: {grade_letter}. Thank you."
    template_body_am = template.body_am if template else "ክቡር ወላጅ፣ {student_name} በ {subject_name} ({test_name}) ፈተና {score}/{max_score} ({percentage}%) በ {school_name} አስመዝግቧል/ለች:: ደረጃ: {grade_letter}:: እናመሰግናለን::"

    # Recent dispatches log
    recent_logs = ExamResultSMSLog.objects.filter(school=school).select_related(
        'student', 'parent__user', 'assessment_component__subject', 'sent_by'
    ).order_by('-sent_at')[:20]

    return render(request, 'assessments/exam_results_sms.html', {
        'school': school,
        'ay': ay,
        'sem': sem,
        'grades': grades,
        'sections': sections,
        'subjects': subjects,
        'components': components,
        'selected_grade_id': grade_id,
        'selected_section_id': section_id,
        'selected_subject_id': subject_id,
        'selected_component_id': component_id,
        'selected_component': selected_component,
        'selected_section': selected_section,
        'selected_subject': selected_subject,
        'recipients': recipients,
        'stats': stats,
        'template_body_en': template_body_en,
        'template_body_am': template_body_am,
        'recent_logs': recent_logs,
        'sms_gateway_info': NotificationService.get_active_provider_info(),
        'telegram_bot_configured': bool(os.environ.get('TELEGRAM_BOT_TOKEN')),
        'email_configured': bool(getattr(settings, 'EMAIL_HOST_USER', None) or os.environ.get('EMAIL_HOST_USER') or getattr(settings, 'EMAIL_BACKEND', None)),
    })


@login_required
@require_POST
def exam_results_sms_send_api(request):
    """
    POST API to dispatch exam results via SMS, Telegram, and/or Email to parents.
    Supports sending to all students in class or a selected subset across multi-channels.
    """
    school = get_school(request)
    if not school:
        return JsonResponse({'success': False, 'error': 'School context missing.'}, status=400)

    try:
        data = json.loads(request.body) if request.content_type == 'application/json' else request.POST
    except Exception:
        data = request.POST

    component_id = data.get('component_id')
    section_id = data.get('section_id')
    student_ids_raw = data.get('student_ids')
    custom_message = data.get('custom_message', '').strip()
    lang = data.get('lang', 'pref')  # 'am', 'en', or 'pref'
    channels_raw = data.get('channels')

    channels = ['SMS']
    if channels_raw:
        if isinstance(channels_raw, list):
            channels = [str(c).upper().strip() for c in channels_raw if str(c).strip()]
        elif isinstance(channels_raw, str):
            channels = [c.upper().strip() for c in channels_raw.split(',') if c.strip()]
    if not channels:
        channels = ['SMS']

    if not component_id:
        return JsonResponse({'success': False, 'error': 'Assessment component / Test ID is required.'}, status=400)

    component = get_object_or_404(AssessmentComponent, id=component_id, school=school)
    section = Section.objects.filter(id=section_id, school=school).first() if section_id else None

    # Permission verification
    if not check_can_dispatch_sms(request.user, section=section, subject=component.subject, school=school):
        return JsonResponse({'success': False, 'error': 'You do not have permission to dispatch SMS for this subject/section.'}, status=403)

    student_ids = None
    if student_ids_raw:
        if isinstance(student_ids_raw, str):
            student_ids = [s.strip() for s in student_ids_raw.split(',') if s.strip()]
        elif isinstance(student_ids_raw, list):
            student_ids = [str(s).strip() for s in student_ids_raw if str(s).strip()]

    job = start_job(school, request.user, BulkMessageJob.KIND_EXAM_RESULTS, {
        'component_id': component.pk,
        'component_name': component.name,
        'section_id': section.pk if section else None,
        'student_ids': student_ids,
        'custom_message': custom_message or None,
        'lang': lang,
        'channels': channels,
    })
    return bulk_job_response(job)


@login_required
def exam_results_sms_preview_modal_api(request, component_id, section_id):
    """
    JSON API returning student marks, parent details, and rendered messages for the Gradebook modal.
    Enables instant one-click 'Send Test 1 SMS' right inside the Mark Entry Grid without full page reload.
    """
    school = get_school(request)
    if not school:
        return JsonResponse({'success': False, 'error': 'School context missing.'}, status=400)

    component = get_object_or_404(AssessmentComponent, id=component_id, school=school)
    section = get_object_or_404(Section, id=section_id, school=school)

    if not check_can_dispatch_sms(request.user, section=section, subject=component.subject, school=school):
        return JsonResponse({'success': False, 'error': 'Unauthorized.'}, status=403)

    recipients = ExamResultSMSService.get_component_results_for_dispatch(
        school=school,
        component=component,
        section=section
    )

    stats = {
        'total': len(recipients),
        'with_marks': sum(1 for r in recipients if r['has_mark']),
        'with_phone': sum(1 for r in recipients if r['has_phone']),
        'can_dispatch': sum(1 for r in recipients if r.get('can_dispatch')),
        'already_sent': sum(1 for r in recipients if r['already_sent']),
    }

    # Fetch default template
    template = SMSTemplate.objects.filter(school=school, template_type=SMSTemplateType.EXAM_RESULT, is_active=True).first()
    template_body_en = template.body_en if template else "Dear Parent, {student_name} scored {score}/{max_score} ({percentage}%) in {subject_name} ({test_name}) at {school_name}. Grade: {grade_letter}. Thank you."
    template_body_am = template.body_am if template else "ክቡር ወላጅ፣ {student_name} በ {subject_name} ({test_name}) ፈተና {score}/{max_score} ({percentage}%) በ {school_name} አስመዝግቧል/ለች:: ደረጃ: {grade_letter}:: እናመሰግናለን::"

    return JsonResponse({
        'success': True,
        'component': {
            'id': component.id,
            'name': component.name,
            'max_marks': float(component.max_marks or 100.0),
            'weight': float(component.weight or 0.0),
            'subject_name': component.subject.name if component.subject else 'Subject',
            'grade_name': section.grade.name if section.grade else '',
            'section_name': section.name,
        },
        'stats': stats,
        'template_body_en': template_body_en,
        'template_body_am': template_body_am,
        'recipients': recipients
    })


@login_required
def test_all_subjects_sms_preview_modal_api(request, section_id):
    """
    JSON API for the Quick Test All-Subjects Modal inside the Mark Entry Grid.
    Returns aggregated marks for a given test (e.g. 'Test 1' or 'Continuous Assessment')
    across ALL subjects enrolled by students in the section.
    """
    school = get_school(request)
    if not school:
        return JsonResponse({'success': False, 'error': 'School context missing.'}, status=400)

    section = get_object_or_404(Section, id=section_id, school=school)
    if not check_can_dispatch_sms(request.user, section=section, school=school):
        return JsonResponse({'success': False, 'error': 'Unauthorized.'}, status=403)

    available_tests = TestAllSubjectsSMSService.get_available_tests_for_section(school, section)
    test_name = request.GET.get('test_name', '').strip()
    if not test_name and available_tests:
        test_name = available_tests[0]

    recipients = TestAllSubjectsSMSService.get_test_all_subjects_results_for_dispatch(
        school=school,
        section=section,
        test_name=test_name
    )

    stats = {
        'total': len(recipients),
        'with_marks': sum(1 for r in recipients if r['has_marks']),
        'with_phone': sum(1 for r in recipients if r['has_phone']),
        'can_dispatch': sum(1 for r in recipients if r.get('can_dispatch')),
        'already_sent': sum(1 for r in recipients if r['already_sent']),
    }

    template_body_en = "Dear Parent, {student_name}'s {test_name} Results across all subjects at {school_name}:\n{subjects_summary}\nTotal: {total_score}/{total_max} ({percentage}%) | Grade: {grade}. Thank you."
    template_body_am = "ክቡር ወላጅ፣ የ{student_name} የ{test_name} ውጤት በሁሉም የትምህርት አይነቶች በ{school_name}፦\n{subjects_summary}\nድምር፦ {total_score}/{total_max} ({percentage}%) | ደረጃ፦ {grade}። እናመሰግናለን።"

    return JsonResponse({
        'success': True,
        'test_name': test_name,
        'available_tests': available_tests,
        'section_info': {
            'id': section.id,
            'name': section.name,
            'grade_name': section.grade.name if section.grade else '',
        },
        'stats': stats,
        'template_body_en': template_body_en,
        'template_body_am': template_body_am,
        'recipients': recipients
    })


@login_required
@require_POST
def test_all_subjects_sms_send_api(request):
    """
    JSON endpoint to dispatch a single test across all subjects in one message.
    """
    school = get_school(request)
    if not school:
        return JsonResponse({'success': False, 'error': 'School context missing.'}, status=400)

    try:
        body = json.loads(request.body.decode('utf-8'))
    except Exception:
        return JsonResponse({'success': False, 'error': 'Invalid JSON body.'}, status=400)

    section_id = body.get('section_id')
    test_name = (body.get('test_name') or '').strip()
    student_ids = body.get('student_ids', [])
    lang = body.get('lang', 'pref')
    channels = body.get('channels', ['SMS'])
    custom_msg = body.get('custom_message', '')

    if not section_id or not test_name:
        return JsonResponse({'success': False, 'error': 'section_id and test_name are required.'}, status=400)

    section = get_object_or_404(Section, id=section_id, school=school)
    if not check_can_dispatch_sms(request.user, section=section, school=school):
        return JsonResponse({'success': False, 'error': 'Unauthorized.'}, status=403)

    job = start_job(school, request.user, BulkMessageJob.KIND_TEST_ALL_SUBJECTS, {
        'section_id': section.pk,
        'test_name': test_name,
        'student_ids': student_ids,
        'custom_message': custom_msg,
        'lang': lang,
        'channels': channels,
    })
    return bulk_job_response(job)
@login_required
def exam_results_sms_history(request):
    """
    Audit and history view of all exam result SMS dispatches across the school.
    """
    school = get_school(request)
    if not school:
        messages.error(request, "School context required.")
        return redirect('index')

    if not check_can_dispatch_sms(request.user):
        messages.error(request, "Unauthorized.")
        return redirect('assessments:mark_entry')

    logs_qs = ExamResultSMSLog.objects.filter(school=school).select_related(
        'student', 'parent__user', 'assessment_component__subject', 'sent_by'
    ).order_by('-sent_at')

    # Status / search filter
    status = request.GET.get('status')
    if status:
        logs_qs = logs_qs.filter(status=status)

    q = request.GET.get('q', '').strip()
    if q:
        logs_qs = logs_qs.filter(
            Q(student__first_name__icontains=q) |
            Q(student__last_name__icontains=q) |
            Q(student__student_id__icontains=q) |
            Q(recipient_phone__icontains=q) |
            Q(assessment_component__name__icontains=q)
        )

    return render(request, 'assessments/exam_results_sms_history.html', {
        'school': school,
        'logs': logs_qs[:200],
        'total_count': logs_qs.count(),
        'selected_status': status,
        'query': q,
    })


# ============================================================================
# Report Card SMS Dispatcher Views & Endpoints
# ============================================================================

@login_required
def report_cards_sms_dashboard(request):
    """
    Dedicated Report Cards SMS Dispatcher Center.
    Allows administrators and teachers to select Grade, Section, and Semester (or Annual),
    review student averages, section ranks, conduct grades, and parent contacts,
    and dispatch report card summaries to parents with one click.
    """
    school = get_school(request)
    if not school:
        messages.error(request, "School context required.")
        return redirect('index')

    if not check_can_dispatch_sms(request.user):
        messages.error(request, "Unauthorized access to Report Card SMS Center.")
        return redirect('assessments:report_cards')

    ensure_default_sms_templates(school)
    ay, current_sem = get_active_term(request)

    grade_id = request.GET.get('grade_id') or ''
    section_id = request.GET.get('section_id') or ''
    period_id = request.GET.get('period_id') or (str(current_sem.id) if current_sem else '')
    is_annual = request.GET.get('is_annual') == '1' or period_id == 'annual'

    # Filter grades & sections
    grades = Grade.objects.filter(school=school).order_by('level', 'name')
    sections = Section.objects.filter(school=school).select_related('grade').order_by('grade__level', 'name')
    if grade_id:
        sections = sections.filter(grade_id=grade_id)

    # Periods
    periods = AcademicPeriod.objects.filter(school=school).order_by('start_date')
    if ay:
        periods = periods.filter(academic_year=ay)

    selected_period = None
    if not is_annual and period_id and period_id != 'annual':
        selected_period = periods.filter(id=period_id).first()
        if not selected_period and current_sem:
            selected_period = current_sem

    selected_section = None
    if section_id:
        selected_section = sections.filter(id=section_id).first()
    elif sections.exists():
        selected_section = sections.first()
        section_id = str(selected_section.id)

    recipients = []
    stats = {'total_students': 0, 'has_marks': 0, 'valid_phones': 0, 'missing_phones': 0, 'already_sent': 0}

    if selected_section:
        recipients = ReportCardSMSService.get_section_report_cards_for_dispatch(
            school=school,
            section=selected_section,
            period=selected_period,
            is_annual=is_annual
        )
        stats['total_students'] = len(recipients)
        stats['has_marks'] = sum(1 for r in recipients if r['has_marks'])
        stats['valid_phones'] = sum(1 for r in recipients if r['has_phone'])
        stats['missing_phones'] = sum(1 for r in recipients if not r['has_phone'])
        stats['already_sent'] = sum(1 for r in recipients if r['already_sent'])

    tpl = SMSTemplate.objects.filter(school=school, template_type=SMSTemplateType.REPORT_CARD, is_active=True).first()
    template_body_en = tpl.body_en if tpl else ""
    template_body_am = tpl.body_am if tpl else ""

    return render(request, 'assessments/report_cards_sms.html', {
        'school': school,
        'ay': ay,
        'periods': periods,
        'selected_period': selected_period,
        'is_annual': is_annual,
        'grades': grades,
        'sections': sections,
        'selected_grade_id': grade_id,
        'selected_section_id': section_id,
        'selected_section': selected_section,
        'recipients': recipients,
        # Only what the live preview shows, for the first student
        'preview_sample': [
            {key: r[key] for key in ('rendered_sms_en', 'rendered_sms_am', 'preferred_lang')} for r in recipients[:1]
        ],
        'stats': stats,
        'template_body_en': template_body_en,
        'template_body_am': template_body_am,
        'sms_gateway_info': NotificationService.get_active_provider_info(),
        'telegram_bot_configured': bool(os.environ.get('TELEGRAM_BOT_TOKEN')),
        'email_configured': bool(getattr(settings, 'EMAIL_HOST_USER', None) or os.environ.get('EMAIL_HOST_USER') or getattr(settings, 'EMAIL_BACKEND', None)),
    })


@login_required
@require_POST
def report_cards_sms_send_api(request):
    """
    POST API to dispatch report card notifications via SMS, Telegram, and/or Email.
    """
    school = get_school(request)
    if not school:
        return JsonResponse({'success': False, 'error': 'School context required'}, status=400)

    try:
        data = json.loads(request.body.decode('utf-8'))
    except Exception:
        data = request.POST

    section_id = data.get('section_id')
    if not section_id:
        return JsonResponse({'success': False, 'error': 'Section ID is required.'}, status=400)

    try:
        section = Section.objects.get(id=section_id, school=school)
    except (Section.DoesNotExist, ValueError, TypeError):
        return JsonResponse({'success': False, 'error': 'Selected section does not exist or is invalid.'}, status=404)

    if not check_can_dispatch_sms(request.user, section=section, school=school):
        return JsonResponse({'success': False, 'error': 'Unauthorized to dispatch SMS for this section.'}, status=403)

    period_id = data.get('period_id')
    is_annual = data.get('is_annual') in (True, 'true', '1') or period_id == 'annual'
    student_ids_raw = data.get('student_ids')
    custom_message = data.get('custom_message') or None
    lang_override = data.get('lang') or 'pref'
    channels_raw = data.get('channels')

    channels = ['SMS']
    if channels_raw:
        if isinstance(channels_raw, list):
            channels = [str(c).upper().strip() for c in channels_raw if str(c).strip()]
        elif isinstance(channels_raw, str):
            channels = [c.upper().strip() for c in channels_raw.split(',') if c.strip()]
    if not channels:
        channels = ['SMS']

    student_ids = None
    if student_ids_raw:
        if isinstance(student_ids_raw, str):
            student_ids = [s.strip() for s in student_ids_raw.split(',') if s.strip()]
        elif isinstance(student_ids_raw, list):
            student_ids = [str(s).strip() for s in student_ids_raw if str(s).strip()]

    period = None
    if not is_annual and period_id and period_id != 'annual':
        period = AcademicPeriod.objects.filter(id=period_id, school=school).first()

    if not period and not is_annual:
        ay, sem = get_active_term(request)
        period = sem

    job = start_job(school, request.user, BulkMessageJob.KIND_REPORT_CARDS, {
        'section_id': section.pk,
        'period_id': period.pk if period else None,
        'is_annual': bool(is_annual),
        'student_ids': student_ids,
        'custom_message': custom_message,
        'lang': lang_override,
        'channels': channels,
    })
    return bulk_job_response(job)


@login_required
def report_cards_sms_preview_modal_api(request, section_id):
    """
    JSON API called by the interactive Report Cards page modal to preview
    the student roster, scores, and parent contacts before dispatching.
    """
    school = get_school(request)
    if not school:
        return JsonResponse({'success': False, 'error': 'School context required'}, status=400)

    try:
        section = Section.objects.get(id=section_id, school=school)
    except (Section.DoesNotExist, ValueError, TypeError):
        return JsonResponse({'success': False, 'error': 'Section not found'}, status=404)

    if not check_can_dispatch_sms(request.user, section=section, school=school):
        return JsonResponse({'success': False, 'error': 'Unauthorized'}, status=403)

    period_id = request.GET.get('period_id')
    is_annual = request.GET.get('is_annual') in (True, 'true', '1') or period_id == 'annual'

    period = None
    if not is_annual and period_id and period_id != 'annual':
        period = AcademicPeriod.objects.filter(id=period_id, school=school).first()

    if not period and not is_annual:
        ay, sem = get_active_term(request)
        period = sem

    try:
        recipients = ReportCardSMSService.get_section_report_cards_for_dispatch(
            school=school,
            section=section,
            period=period,
            is_annual=is_annual
        )

        stats = {
            'total_students': len(recipients),
            'has_marks': sum(1 for r in recipients if r['has_marks']),
            'valid_phones': sum(1 for r in recipients if r['has_phone']),
            'missing_phones': sum(1 for r in recipients if not r['has_phone']),
            'can_dispatch': sum(1 for r in recipients if r.get('can_dispatch')),
            'already_sent': sum(1 for r in recipients if r['already_sent']),
        }

        tpl = SMSTemplate.objects.filter(school=school, template_type=SMSTemplateType.REPORT_CARD, is_active=True).first()
        from apps.communication.services import DEFAULT_SMS_TEMPLATES
        template_body_en = tpl.body_en if tpl else DEFAULT_SMS_TEMPLATES[SMSTemplateType.REPORT_CARD]['body_en']
        template_body_am = tpl.body_am if tpl else DEFAULT_SMS_TEMPLATES[SMSTemplateType.REPORT_CARD]['body_am']

        period_display = "Annual Cumulative" if is_annual else (period.name if period else "Current Semester")

        return JsonResponse({
            'success': True,
            'section_info': {
                'id': section.id,
                'name': section.name,
                'grade_name': section.grade.name if section.grade else '',
                'period_name': period_display,
                'is_annual': is_annual,
            },
            'stats': stats,
            'template_body_en': template_body_en,
            'template_body_am': template_body_am,
            'recipients': recipients
        })
    except Exception as e:
        logger.exception("Failed to preview report card modal")
        return JsonResponse({'success': False, 'error': f"Failed to preview report card: {str(e)}"}, status=500)


@login_required
def report_cards_sms_history(request):
    """
    Audit trail view of all report card summary SMS dispatches across the school.
    """
    school = get_school(request)
    if not school:
        messages.error(request, "School context required.")
        return redirect('index')

    if not check_can_dispatch_sms(request.user):
        messages.error(request, "Unauthorized.")
        return redirect('assessments:report_cards')

    logs_qs = ReportCardSMSLog.objects.filter(school=school).select_related(
        'student', 'parent__user', 'period', 'academic_year', 'sent_by'
    ).order_by('-sent_at')

    status = request.GET.get('status')
    if status:
        logs_qs = logs_qs.filter(status=status)

    q = request.GET.get('q', '').strip()
    if q:
        logs_qs = logs_qs.filter(
            Q(student__first_name__icontains=q) |
            Q(student__last_name__icontains=q) |
            Q(student__student_id__icontains=q) |
            Q(recipient_phone__icontains=q)
        )

    return render(request, 'assessments/report_cards_sms_history.html', {
        'school': school,
        'logs': logs_qs[:200],
        'total_count': logs_qs.count(),
        'selected_status': status,
        'query': q,
    })



# ─── Background bulk-messaging jobs ─────────────────────────────────────────
def _format_exam_results(summary, params):
    channels = params.get('channels') or ['SMS']
    name = params.get('component_name', '')
    breakdown = []
    if summary.get('sms_dispatched'):
        breakdown.append(f"SMS: {summary['sms_dispatched']}")
    if summary.get('telegram_dispatched'):
        breakdown.append(f"Telegram Bot: {summary['telegram_dispatched']}")
    if summary.get('email_dispatched'):
        breakdown.append(f"Email: {summary['email_dispatched']}")
    info = f" ({', '.join(breakdown)})" if breakdown else ""
    names = [n for c, n in (('SMS', 'SMS'), ('TELEGRAM', 'Telegram Bot'), ('EMAIL', 'Email')) if c in channels]
    display = ', '.join(names) or 'selected channels'
    n = summary.get('dispatched', 0)
    if channels == ['SMS']:
        msg = f"Dispatched {n} SMS alert{'s' if n != 1 else ''} to parents for '{name}'."
    else:
        msg = f"Successfully dispatched exam results to {n} parent{'s' if n != 1 else ''} for '{name}' via {display}{info}."
    if summary.get('skipped_no_phone', 0) > 0 and channels == ['SMS']:
        msg += f" ({summary['skipped_no_phone']} skipped due to missing parent phone number)."
    if summary.get('failed', 0) > 0 and n == 0 and summary.get('failure_reasons'):
        msg += f" (Note: {summary['failure_reasons'][0]})"
    return {'success': True, 'message': msg, 'summary': summary}


def _format_test_all_subjects(summary, params):
    return {
        'success': True,
        'message': f"Dispatched '{params.get('test_name', '')}' across all subjects to {summary.get('dispatched', 0)} parents.",
        'summary': summary,
        'dispatched': summary.get('dispatched', 0),
    }


def _format_report_cards(summary, params):
    breakdown = []
    if summary.get('sms_dispatched'):
        breakdown.append(f"SMS: {summary['sms_dispatched']}")
    if summary.get('telegram_dispatched'):
        breakdown.append(f"Telegram: {summary['telegram_dispatched']}")
    if summary.get('email_dispatched'):
        breakdown.append(f"Email: {summary['email_dispatched']}")
    return {
        'success': True,
        'dispatched': summary.get('dispatched', 0),
        'sms_dispatched': summary.get('sms_dispatched', 0),
        'telegram_dispatched': summary.get('telegram_dispatched', 0),
        'email_dispatched': summary.get('email_dispatched', 0),
        'channel_summary_str': ", ".join(breakdown),
        'skipped_no_phone': summary.get('skipped_no_phone', 0),
        'failed': summary.get('failed', 0),
        'total_students': summary.get('total_students', 0),
        'failure_reasons': summary.get('failure_reasons', []),
        'details': summary.get('details', []),
    }


_JOB_FORMATTERS = {
    BulkMessageJob.KIND_EXAM_RESULTS: _format_exam_results,
    BulkMessageJob.KIND_TEST_ALL_SUBJECTS: _format_test_all_subjects,
    BulkMessageJob.KIND_REPORT_CARDS: _format_report_cards,
}


def bulk_job_response(job):
    """Finished job: the same JSON the page always got. Queued/running: a job id to poll."""
    if job.status == BulkMessageJob.STATUS_DONE:
        return JsonResponse(_JOB_FORMATTERS[job.kind](job.result, job.params))
    if job.status == BulkMessageJob.STATUS_FAILED:
        return JsonResponse({'success': False, 'error': f'Failed to send messages: {job.error}'}, status=500)
    return JsonResponse({
        'success': True,
        'queued': True,
        'job_id': str(job.pk),
        'status': job.status,
        'status_url': reverse('assessments:bulk_message_job_status', args=[job.pk]),
        'message': 'Sending in the background. You can leave this page; results appear in the history.',
    }, status=202)


@login_required
def bulk_message_job_status(request, job_id):
    """Poll a background bulk-messaging job started by the current user."""
    job = get_object_or_404(BulkMessageJob, pk=job_id)
    if job.created_by_id != request.user.pk and not request.user.is_superuser:
        return JsonResponse({'success': False, 'error': 'Not found'}, status=404)
    return bulk_job_response(job)
