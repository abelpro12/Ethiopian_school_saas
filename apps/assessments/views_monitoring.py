import logging
import datetime
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.db.models import Q
from django.views.decorators.http import require_POST

from apps.academics.templatetags.common_tags import grade_label
from apps.tenants.utils import get_school
from apps.accounts.models import User, UserRole
from apps.academics.models import Section, Subject
from apps.enrollment.models import StudentEnrollment, EnrollmentStatus
from apps.assessments.models import (
    StudentMonitoringSheet, StudentMonitoringEntry, PerformanceRating,
    AcademicIntervention, InterventionType, InterventionStatus
)
from apps.assessments.views import get_active_term
from apps.audit.services import AuditService
from apps.teachers.rubric_definitions import (
    STUDENT_PERFORMANCE_RATINGS, STUDENT_RUBRIC_CRITERIA
)


@login_required
def student_monitoring_dashboard(request):
    """
    Executive & Teacher Dashboard for Student Performance Monitoring.
    Tracks lesson and bi-weekly evaluations of attendance, punctuality, participation,
    homework commitment, and learning progress using Seattle Academy's E/S/N/P rubric.
    """
    school = get_school(request)
    ay, sem = get_active_term(request)
    user = request.user

    # Filtering
    section_id = request.GET.get('section_id')
    subject_id = request.GET.get('subject_id')
    teacher_id = request.GET.get('teacher_id')
    date_filter = request.GET.get('date')

    sheets_qs = StudentMonitoringSheet.objects.filter(school=school).select_related(
        'teacher', 'subject', 'section', 'section__grade', 'academic_year', 'period'
    ).prefetch_related('entries')

    # If teacher role, show own sheets or all if admin
    is_teacher = user.role == UserRole.TEACHER
    is_admin = user.role in [UserRole.SUPER_ADMIN, UserRole.SCHOOL_ADMIN, UserRole.PRINCIPAL]

    if is_teacher and not is_admin:
        sheets_qs = sheets_qs.filter(teacher=user)

    if ay:
        sheets_qs = sheets_qs.filter(academic_year=ay)
    if section_id:
        sheets_qs = sheets_qs.filter(section_id=section_id)
    if subject_id:
        sheets_qs = sheets_qs.filter(subject_id=subject_id)
    if teacher_id and is_admin:
        sheets_qs = sheets_qs.filter(teacher_id=teacher_id)
    if date_filter:
        sheets_qs = sheets_qs.filter(date=date_filter)

    sheets = sheets_qs.order_by('-date', '-created_at')[:50]

    # Stats
    total_sheets = sheets_qs.count()
    all_entries = StudentMonitoringEntry.objects.filter(sheet__school=school)
    if ay:
        all_entries = all_entries.filter(sheet__academic_year=ay)
    if is_teacher and not is_admin:
        all_entries = all_entries.filter(sheet__teacher=user)

    total_evaluated = all_entries.count()
    flagged_intervention = all_entries.filter(Q(overall_performance__in=['N', 'P']) | Q(intervention_needed=True)).count()
    excellent_count = all_entries.filter(overall_performance='E').count()
    satisfactory_count = all_entries.filter(overall_performance='S').count()

    # Dropdown data
    sections = Section.objects.filter(school=school, is_active=True).select_related('grade').order_by('grade__name', 'name')
    subjects = Subject.objects.filter(school=school).order_by('name')
    teachers = User.objects.filter(school=school, role=UserRole.TEACHER).order_by('first_name', 'last_name')

    context = {
        'school': school,
        'active_year': ay,
        'active_period': sem,
        'sheets': sheets,
        'total_sheets': total_sheets,
        'total_evaluated': total_evaluated,
        'flagged_intervention': flagged_intervention,
        'excellent_count': excellent_count,
        'satisfactory_count': satisfactory_count,
        'sections': sections,
        'subjects': subjects,
        'teachers': teachers,
        'selected_section_id': int(section_id) if section_id else None,
        'selected_subject_id': int(subject_id) if subject_id else None,
        'selected_teacher_id': int(teacher_id) if teacher_id else None,
        'date_filter': date_filter,
        'is_admin': is_admin,
        'is_teacher': is_teacher,
        'rating_defs': STUDENT_PERFORMANCE_RATINGS,
        'rubric_criteria': STUDENT_RUBRIC_CRITERIA,
    }
    return render(request, 'assessments/student_monitoring_dashboard.html', context)


@login_required
def create_monitoring_sheet(request):
    """Initializes a new monitoring sheet for a section, subject, and date."""
    school = get_school(request)
    ay, sem = get_active_term(request)
    user = request.user

    if request.method == 'POST':
        section_id = request.POST.get('section_id')
        subject_id = request.POST.get('subject_id')
        from apps.academics.ethiopian_date import get_current_today
        date_str = request.POST.get('date') or str(get_current_today())
        week_label = request.POST.get('week_label', 'Bi-Weekly Evaluation')
        notes = request.POST.get('notes', '')

        try:
            section = Section.objects.get(id=section_id, school=school)
            subject = Subject.objects.get(id=subject_id, school=school)
            eval_date = datetime.datetime.strptime(date_str, '%Y-%m-%d').date()

            teacher_user = user
            if user.role != UserRole.TEACHER and request.POST.get('teacher_id'):
                teacher_user = User.objects.get(id=request.POST.get('teacher_id'), school=school)

            sheet, created = StudentMonitoringSheet.objects.get_or_create(
                school=school,
                academic_year=ay,
                section=section,
                subject=subject,
                date=eval_date,
                defaults={
                    'period': sem,
                    'teacher': teacher_user,
                    'week_label': week_label,
                    'date_of_report': eval_date,
                    'teacher_signature': teacher_user.get_full_name() or teacher_user.username,
                    'notes': notes,
                }
            )

            # Auto-populate entries for all active students in section
            enrollments = StudentEnrollment.objects.filter(
                school=school,
                section=section,
                academic_year=ay,
                status=EnrollmentStatus.ACTIVE
            ).select_related('student')

            for enr in enrollments:
                StudentMonitoringEntry.objects.get_or_create(
                    school=school,
                    sheet=sheet,
                    student=enr.student,
                    defaults={
                        'overall_performance': PerformanceRating.SATISFACTORY,
                        'attendance_punctuality': PerformanceRating.EXCELLENT,
                        'teacher_question_response': PerformanceRating.SATISFACTORY,
                        'student_question_response': PerformanceRating.SATISFACTORY,
                        'homework_activities': PerformanceRating.SATISFACTORY,
                        'learning_progress': PerformanceRating.SATISFACTORY,
                    }
                )

            messages.success(request, f"Monitoring sheet created for {section.name} ({subject.name}). Record your evaluations below.")
            return redirect('assessments:monitoring_sheet_entry', sheet_id=sheet.id)

        except Exception as e:
            messages.error(request, f"Error creating monitoring sheet: {e}")
            return redirect('assessments:student_monitoring')

    return redirect('assessments:student_monitoring')


@login_required
def student_monitoring_sheet_entry(request, sheet_id):
    """
    Interactive Lesson & Bi-Weekly Student Performance Evaluation Grid.
    Teachers record E, S, N, P for all students with 1-click pills, auto-intervention
    flagging for students rated N & P, and live saving.
    """
    school = get_school(request)
    sheet = get_object_or_404(
        StudentMonitoringSheet.objects.select_related('section', 'section__grade', 'subject', 'teacher', 'academic_year', 'period'),
        id=sheet_id,
        school=school
    )

    # Permission check: Teacher of the sheet or Admin
    is_admin = request.user.role in [UserRole.SUPER_ADMIN, UserRole.SCHOOL_ADMIN, UserRole.PRINCIPAL]
    if request.user != sheet.teacher and not is_admin:
        messages.error(request, "You are not authorized to edit this monitoring sheet.")
        return redirect('assessments:student_monitoring')

    # Ensure all enrolled students in section have an entry in this sheet
    enrollments = StudentEnrollment.objects.filter(
        school=school,
        section=sheet.section,
        academic_year=sheet.academic_year,
        status=EnrollmentStatus.ACTIVE
    ).select_related('student')

    for enr in enrollments:
        StudentMonitoringEntry.objects.get_or_create(
            school=school,
            sheet=sheet,
            student=enr.student,
            defaults={
                'overall_performance': PerformanceRating.SATISFACTORY,
                'attendance_punctuality': PerformanceRating.EXCELLENT,
                'teacher_question_response': PerformanceRating.SATISFACTORY,
                'student_question_response': PerformanceRating.SATISFACTORY,
                'homework_activities': PerformanceRating.SATISFACTORY,
                'learning_progress': PerformanceRating.SATISFACTORY,
            }
        )

    # Handle Batch Save Form Submission
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'save_entries':
            entries = sheet.entries.select_related('student').all()
            updated_count = 0
            for entry in entries:
                pid = str(entry.student.id)
                overall = request.POST.get(f"overall_{pid}", entry.overall_performance)
                att = request.POST.get(f"att_{pid}", entry.attendance_punctuality)
                t_que = request.POST.get(f"t_que_{pid}", entry.teacher_question_response)
                s_que = request.POST.get(f"s_que_{pid}", entry.student_question_response)
                hw = request.POST.get(f"hw_{pid}", entry.homework_activities)
                prog = request.POST.get(f"prog_{pid}", entry.learning_progress)
                remarks = request.POST.get(f"remarks_{pid}", entry.remarks or '')

                valid_codes = ['E', 'S', 'N', 'P']
                if overall in valid_codes:
                    entry.overall_performance = overall
                if att in valid_codes:
                    entry.attendance_punctuality = att
                if t_que in valid_codes:
                    entry.teacher_question_response = t_que
                if s_que in valid_codes:
                    entry.student_question_response = s_que
                if hw in valid_codes:
                    entry.homework_activities = hw
                if prog in valid_codes:
                    entry.learning_progress = prog
                entry.remarks = remarks

                # Auto flag intervention if N or P
                if overall in ['N', 'P']:
                    entry.intervention_needed = True

                entry.save()
                updated_count += 1

            # Update sheet header fields if provided
            sheet.week_label = request.POST.get('week_label', sheet.week_label)
            sheet.teacher_signature = request.POST.get('teacher_signature', sheet.teacher_signature)
            sheet.notes = request.POST.get('notes', sheet.notes)
            rep_date = request.POST.get('date_of_report')
            if rep_date:
                try:
                    sheet.date_of_report = datetime.datetime.strptime(rep_date, '%Y-%m-%d').date()
                except Exception:
                    logging.getLogger(__name__).warning('Suppressed error in student_monitoring_sheet_entry()', exc_info=True)
            sheet.save()

            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                return JsonResponse({
                    'success': True,
                    'message': f"Successfully saved evaluations for {updated_count} students.",
                    'flagged_count': sheet.flagged_intervention_count
                })

            messages.success(request, f"Evaluations saved for {updated_count} students.")
            return redirect('assessments:monitoring_sheet_entry', sheet_id=sheet.id)

    entries = sheet.entries.select_related('student', 'intervention').order_by('student__first_name', 'student__last_name')

    # Summary counts on this sheet
    counts = {
        'E': entries.filter(overall_performance='E').count(),
        'S': entries.filter(overall_performance='S').count(),
        'N': entries.filter(overall_performance='N').count(),
        'P': entries.filter(overall_performance='P').count(),
    }

    context = {
        'school': school,
        'sheet': sheet,
        'entries': entries,
        'counts': counts,
        'rating_defs': STUDENT_PERFORMANCE_RATINGS,
        'rubric_criteria': STUDENT_RUBRIC_CRITERIA,
        'is_admin': is_admin,
    }
    return render(request, 'assessments/student_monitoring_sheet.html', context)


@login_required
@require_POST
def quick_save_monitoring_entry(request):
    """AJAX single-cell / single-student rating update for frictionless UX."""
    school = get_school(request)
    entry_id = request.POST.get('entry_id')
    field = request.POST.get('field')
    value = request.POST.get('value', '')

    valid_fields = [
        'overall_performance', 'attendance_punctuality', 'teacher_question_response',
        'student_question_response', 'homework_activities', 'learning_progress', 'remarks'
    ]

    if not entry_id or field not in valid_fields:
        return JsonResponse({'success': False, 'error': 'Invalid parameters'}, status=400)

    if field != 'remarks' and value not in ['E', 'S', 'N', 'P']:
        return JsonResponse({'success': False, 'error': 'Invalid rating value'}, status=400)

    try:
        entry = StudentMonitoringEntry.objects.select_related('sheet').get(id=entry_id, school=school)
        setattr(entry, field, value)
        if field == 'overall_performance':
            entry.intervention_needed = value in ['N', 'P']
        entry.save()

        return JsonResponse({
            'success': True,
            'entry_id': entry.id,
            'field': field,
            'value': value,
            'intervention_needed': entry.intervention_needed,
            'sheet_flagged_count': entry.sheet.flagged_intervention_count,
            'unassigned_flagged_count': entry.sheet.unassigned_flagged_count
        })
    except StudentMonitoringEntry.DoesNotExist:
        return JsonResponse({'success': False, 'error': 'Entry not found'}, status=404)


@login_required
def create_intervention_from_monitoring(request, entry_id):
    """
    1-Click Academic Intervention creation for students falling under N or P.
    Directly fulfills Seattle Academy Rule: 'Take some intervention for those students fall under N & P.'
    Seamlessly transfers teacher remarks and diagnostic observations from Form 5.
    """
    school = get_school(request)
    entry = get_object_or_404(
        StudentMonitoringEntry.objects.select_related('student', 'sheet', 'sheet__subject', 'sheet__section', 'sheet__academic_year', 'sheet__period', 'sheet__teacher'),
        id=entry_id,
        school=school
    )

    if request.method == 'POST':
        intervention_type = request.POST.get('intervention_type', InterventionType.TUTORIAL)
        action_plan = request.POST.get('action_plan', '').strip()
        scheduled_date_str = request.POST.get('scheduled_date')
        sched_date = None
        if scheduled_date_str:
            try:
                sched_date = datetime.datetime.strptime(scheduled_date_str, '%Y-%m-%d').date()
            except Exception:
                logging.getLogger(__name__).warning('Suppressed error in create_intervention_from_monitoring()', exc_info=True)

        # Find active enrollment
        enrollment = StudentEnrollment.objects.filter(
            school=school,
            student=entry.student,
            academic_year=entry.sheet.academic_year,
            status=EnrollmentStatus.ACTIVE
        ).first()

        if not enrollment:
            enrollment = StudentEnrollment.objects.filter(
                school=school,
                student=entry.student,
                status=EnrollmentStatus.ACTIVE
            ).first()

        if not enrollment:
            messages.error(request, "Active student enrollment not found for this academic year.")
            return redirect('assessments:monitoring_sheet_entry', sheet_id=entry.sheet.id)

        # Smart fallback for action plan: prioritizes teacher's monitoring remarks
        if not action_plan:
            if entry.remarks and entry.remarks.strip():
                action_plan = f"Teacher Lesson Note: {entry.remarks.strip()} | Targeted remediation in {entry.sheet.subject.name} ({entry.get_overall_performance_display()})."
            else:
                action_plan = f"Triggered from Bi-Weekly Performance Monitoring ({entry.get_overall_performance_display()}). Targeted support in {entry.sheet.subject.name}."

        intervention = AcademicIntervention.objects.create(
            school=school,
            student=entry.student,
            enrollment=enrollment,
            subject=entry.sheet.subject,
            academic_year=entry.sheet.academic_year,
            period=entry.sheet.period or entry.sheet.academic_year.periods.first(),
            trigger_score=45.0 if entry.overall_performance == 'P' else 55.0,
            threshold_applied=60.0,
            intervention_type=intervention_type,
            status=InterventionStatus.IDENTIFIED,
            assigned_teacher=entry.sheet.teacher,
            created_by=request.user,
            action_plan=action_plan,
            scheduled_date=sched_date or (datetime.date.today() + datetime.timedelta(days=3))
        )

        entry.intervention = intervention
        entry.intervention_needed = True
        entry.save(update_fields=['intervention', 'intervention_needed'])

        AuditService.log_action(
            school=school,
            user=request.user,
            action="CREATE_INTERVENTION_FROM_MONITORING",
            object_type="AcademicIntervention",
            object_id=str(intervention.id),
            details={
                "student": entry.student.full_name,
                "subject": entry.sheet.subject.code,
                "rating": entry.overall_performance,
                "remarks": entry.remarks,
                "sheet_id": entry.sheet.id
            }
        )

        messages.success(request, f"Academic Intervention successfully registered for {entry.student.full_name} in {entry.sheet.subject.name}.")
        return redirect('assessments:monitoring_sheet_entry', sheet_id=entry.sheet.id)

    # Smart keyword detection for suggested intervention type
    suggested_type = InterventionType.TUTORIAL
    remarks_lower = (entry.remarks or '').lower()
    if any(k in remarks_lower for k in ['parent', 'guardian', 'conference', 'meeting', 'family']):
        suggested_type = InterventionType.PARENT_MEETING
    elif any(k in remarks_lower for k in ['peer', 'buddy', 'mentor']):
        suggested_type = InterventionType.PEER_TUTORING
    elif any(k in remarks_lower for k in ['counsel', 'guidance', 'behavior', 'emotional']):
        suggested_type = InterventionType.COUNSELING
    elif any(k in remarks_lower for k in ['contract', 'agreement', 'study plan']):
        suggested_type = InterventionType.BEHAVIOR_CONTRACT

    # Default action plan pre-filled with remarks if available
    if entry.remarks and entry.remarks.strip():
        default_action_plan = f"Diagnosed during Lesson Evaluation: {entry.remarks.strip()}\nPrescribed Remediation: Intensive practice in {entry.sheet.subject.name}, attendance punctuality coaching, and structured exercises to achieve grade-level mastery."
    else:
        default_action_plan = f"Identified during Bi-Weekly Lesson Monitoring for {entry.sheet.subject.name} with rating ({entry.get_overall_performance_display()}).\nSpecific Focus: Attendance punctuality reinforcement, guided in-class question participation, and weekly homework review sessions to achieve Grade-level mastery."

    # Pre-filled context for modal or page
    default_scheduled_date = (datetime.date.today() + datetime.timedelta(days=3)).strftime('%Y-%m-%d')
    context = {
        'school': school,
        'entry': entry,
        'student': entry.student,
        'sheet': entry.sheet,
        'suggested_type': suggested_type,
        'default_action_plan': default_action_plan,
        'default_scheduled_date': default_scheduled_date,
        'intervention_types': InterventionType.choices,
    }
    return render(request, 'assessments/create_intervention_from_monitoring.html', context)


@login_required
@require_POST
def batch_formalize_interventions(request, sheet_id):
    """
    1-Click Batch Formalization:
    Transforms all unassigned N/P rated entries on this monitoring sheet
    into official recorded AcademicIntervention objects, copying teacher remarks
    directly into the intervention action plan, setting appropriate intervention type,
    and linking the records bidirectionally.
    """
    school = get_school(request)
    sheet = get_object_or_404(
        StudentMonitoringSheet.objects.select_related('academic_year', 'period', 'subject', 'teacher', 'section'),
        id=sheet_id,
        school=school
    )

    is_admin = request.user.is_superuser or getattr(request.user, 'role', '') in ['PRINCIPAL', 'VICE_PRINCIPAL', 'SUPER_ADMIN', 'ADMIN']
    if not is_admin and sheet.teacher != request.user:
        messages.error(request, "Permission denied. Only the assigned teacher or administrators can formalize interventions.")
        return redirect('assessments:monitoring_sheet_entry', sheet_id=sheet.id)

    unassigned_entries = sheet.entries.filter(
        Q(overall_performance__in=['N', 'P']) | Q(intervention_needed=True),
        intervention__isnull=True
    ).select_related('student')

    count = 0
    today = datetime.date.today()
    target_date = today + datetime.timedelta(days=3)

    for entry in unassigned_entries:
        enrollment = StudentEnrollment.objects.filter(
            school=school,
            student=entry.student,
            academic_year=sheet.academic_year,
            status=EnrollmentStatus.ACTIVE
        ).first()

        if not enrollment:
            enrollment = StudentEnrollment.objects.filter(
                school=school,
                student=entry.student,
                status=EnrollmentStatus.ACTIVE
            ).first()

        if not enrollment:
            continue

        # Infer smart intervention type from remarks
        remarks_lower = (entry.remarks or '').lower()
        if any(k in remarks_lower for k in ['parent', 'guardian', 'conference', 'meeting', 'family']):
            itype = InterventionType.PARENT_MEETING
        elif any(k in remarks_lower for k in ['peer', 'buddy', 'mentor']):
            itype = InterventionType.PEER_TUTORING
        elif any(k in remarks_lower for k in ['counsel', 'guidance', 'behavior', 'emotional']):
            itype = InterventionType.COUNSELING
        elif any(k in remarks_lower for k in ['contract', 'agreement', 'study plan']):
            itype = InterventionType.BEHAVIOR_CONTRACT
        else:
            itype = InterventionType.TUTORIAL

        # Smart Action Plan synthesis copying teacher remarks
        if entry.remarks and entry.remarks.strip():
            action_plan = f"Teacher Lesson Note: {entry.remarks.strip()} | Targeted remediation in {sheet.subject.name} for rating ({entry.get_overall_performance_display()})."
        else:
            action_plan = f"Identified during Bi-Weekly Performance Monitoring ({entry.get_overall_performance_display()}) in {sheet.subject.name}. Action: Targeted remedial lessons and competency reinforcement."

        trigger_score = 45.0 if entry.overall_performance == 'P' else 55.0

        intervention = AcademicIntervention.objects.create(
            school=school,
            student=entry.student,
            enrollment=enrollment,
            subject=sheet.subject,
            academic_year=sheet.academic_year,
            period=sheet.period or sheet.academic_year.periods.first(),
            trigger_score=trigger_score,
            threshold_applied=60.0,
            intervention_type=itype,
            status=InterventionStatus.IDENTIFIED,
            assigned_teacher=sheet.teacher,
            created_by=request.user,
            action_plan=action_plan,
            scheduled_date=target_date
        )

        entry.intervention = intervention
        entry.intervention_needed = True
        entry.save(update_fields=['intervention', 'intervention_needed'])
        count += 1

    if count > 0:
        AuditService.log_action(
            school=school,
            user=request.user,
            action="BATCH_FORMALIZE_INTERVENTIONS",
            object_type="StudentMonitoringSheet",
            object_id=str(sheet.id),
            details={
                "sheet_id": sheet.id,
                "subject": sheet.subject.code,
                "formalized_count": count
            }
        )
        messages.success(request, f"Successfully formalized {count} academic intervention(s) into official records with teacher remarks transferred.")
    else:
        messages.info(request, "No unassigned flagged students found on this sheet.")

    return redirect('assessments:monitoring_sheet_entry', sheet_id=sheet.id)


@login_required
def print_official_monitoring_sheet(request, sheet_id):
    """
    Renders the exact official Seattle Academy Student Performance Monitoring Form.
    Pixel-perfect match to Page 1 of the owner's PDF for direct A4 printing or PDF export.
    """
    school = get_school(request)
    sheet = get_object_or_404(
        StudentMonitoringSheet.objects.select_related('section', 'section__grade', 'subject', 'teacher', 'academic_year', 'period'),
        id=sheet_id,
        school=school
    )

    entries = sheet.entries.select_related('student').order_by('student__first_name', 'student__last_name')

    context = {
        'school': school,
        'sheet': sheet,
        'entries': entries,
        'rating_defs': STUDENT_PERFORMANCE_RATINGS,
        'rubric_criteria': STUDENT_RUBRIC_CRITERIA,
        'date_display': sheet.date.strftime('%B %d, %Y') if sheet.date else '',
        'report_date_display': sheet.date_of_report.strftime('%B %d, %Y') if sheet.date_of_report else '',
        'teacher_name': sheet.teacher.get_full_name() or sheet.teacher.username,
        'class_display': f"{grade_label(sheet.section.grade.name)} - Section {sheet.section.name}",
    }
    return render(request, 'assessments/print_official_monitoring_sheet.html', context)


@login_required
@require_POST
def delete_monitoring_sheet(request, sheet_id):
    """Deletes a monitoring sheet (admin or owning teacher only)."""
    school = get_school(request)
    sheet = get_object_or_404(StudentMonitoringSheet, id=sheet_id, school=school)

    is_admin = request.user.role in [UserRole.SUPER_ADMIN, UserRole.SCHOOL_ADMIN, UserRole.PRINCIPAL]
    if request.user != sheet.teacher and not is_admin:
        messages.error(request, "Permission denied.")
        return redirect('assessments:student_monitoring')

    sheet.delete()
    messages.success(request, "Monitoring sheet deleted successfully.")
    return redirect('assessments:student_monitoring')
