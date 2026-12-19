"""
Run bulk parent messaging (exam results, test results, report cards) as background jobs.

start_job() queues the job on Celery. If no worker/broker is reachable (local
development) or tasks run eagerly (tests), the job runs inline, so callers
always get either a finished job or a queued one they can poll.
"""
import logging

from django.utils import timezone

from .models import BulkMessageJob

logger = logging.getLogger(__name__)


def _run(job):
    from apps.academics.models import AcademicPeriod, Section
    from apps.accounts.models import User
    from apps.assessments.models import AssessmentComponent
    from .services import ExamResultSMSService, ReportCardSMSService, TestAllSubjectsSMSService

    p = job.params
    school = job.school
    common = dict(
        school=school,
        student_ids=p.get('student_ids') or None,
        custom_message=p.get('custom_message') or None,
        lang_override=p.get('lang'),
        sender_user=User.objects.filter(pk=job.created_by_id).first(),
        channels=p.get('channels') or ['SMS'],
    )
    section = Section.objects.filter(pk=p['section_id'], school=school).first() if p.get('section_id') else None
    if job.kind == BulkMessageJob.KIND_EXAM_RESULTS:
        component = AssessmentComponent.objects.get(pk=p['component_id'], school=school)
        return ExamResultSMSService.bulk_dispatch_results(component=component, section=section, **common)
    if job.kind == BulkMessageJob.KIND_TEST_ALL_SUBJECTS:
        common['custom_message'] = p.get('custom_message') or ''
        common['student_ids'] = p.get('student_ids') or []
        return TestAllSubjectsSMSService.bulk_dispatch_test_all_subjects(section=section, test_name=p['test_name'], **common)
    if job.kind == BulkMessageJob.KIND_REPORT_CARDS:
        period = AcademicPeriod.objects.filter(pk=p['period_id'], school=school).first() if p.get('period_id') else None
        return ReportCardSMSService.bulk_dispatch_report_cards(section=section, period=period, is_annual=bool(p.get('is_annual')), **common)
    raise ValueError(f'Unknown bulk job kind {job.kind}')


def execute(job_id):
    """Run one job to completion; safe to call twice (second call is a no-op)."""
    updated = BulkMessageJob.objects.filter(pk=job_id, status=BulkMessageJob.STATUS_QUEUED).update(
        status=BulkMessageJob.STATUS_RUNNING, started_at=timezone.now())
    if not updated:
        return
    job = BulkMessageJob.objects.select_related('school').get(pk=job_id)
    try:
        summary = _run(job)
        job.result = _json_safe(summary)
        job.status = BulkMessageJob.STATUS_DONE
    except Exception as exc:
        logger.exception('Bulk message job %s failed', job_id)
        job.status = BulkMessageJob.STATUS_FAILED
        job.error = str(exc)[:2000]
    job.finished_at = timezone.now()
    job.save(update_fields=['result', 'status', 'error', 'finished_at'])


def _json_safe(value):
    import json
    from django.core.serializers.json import DjangoJSONEncoder
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder))


def start_job(school, user, kind, params):
    """Create and queue a job; returns it (already finished when it had to run inline)."""
    from .tasks import run_bulk_message_job

    job = BulkMessageJob.objects.create(school=school, created_by=user, kind=kind, params=params)
    try:
        run_bulk_message_job.apply_async(args=[str(job.pk)], retry=False)
    except Exception as exc:  # broker unreachable: run here instead of losing the send
        logger.warning('Celery unavailable (%s); running bulk job %s inline', exc, job.pk)
        execute(job.pk)
    job.refresh_from_db()
    return job
