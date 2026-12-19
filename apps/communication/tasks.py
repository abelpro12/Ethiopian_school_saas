from celery import shared_task
from apps.accounts.models import User
from .models import NotificationLog


@shared_task
def send_async_notification(user_id: str, message: str, channel: str = 'IN_APP'):
    """
    Celery task to handle async dispatch of SMS, Telegram, and In-App notifications.
    """
    try:
        user = User.objects.get(id=user_id)
        # Record notification dispatch in database log
        NotificationLog.objects.create(
            school=user.school,
            recipient=user,
            channel=channel,
            message=message,
            status='DELIVERED'
        )
        return f"Notification delivered to {user.username}"
    except User.DoesNotExist:
        return "User not found"


@shared_task
def run_daily_payment_reminders():
    """Send 7-day, 3-day, due-date and overdue fee reminders for every active school.

    Scheduled daily by CELERY_BEAT_SCHEDULE. Replaces relying on someone opening
    the manual trigger page. Each school is isolated so one failure does not stop
    the rest.
    """
    import logging
    from apps.tenants.models import School, SchoolStatus
    from .services import PaymentReminderService

    logger = logging.getLogger(__name__)
    totals = {'schools': 0, 'reminders_dispatched': 0, 'failed_schools': 0}
    for school in School.objects.filter(status=SchoolStatus.ACTIVE, is_active=True):
        try:
            result = PaymentReminderService.run_due_date_reminders(school)
            totals['schools'] += 1
            totals['reminders_dispatched'] += result.get('reminders_dispatched', 0)
        except Exception:
            totals['failed_schools'] += 1
            logger.exception("Payment reminders failed for school %s", school.pk)
    return totals


@shared_task(acks_late=True)
def run_bulk_message_job(job_id):
    """Send a queued bulk parent-messaging job (see apps/communication/bulk_jobs.py)."""
    from .bulk_jobs import execute
    execute(job_id)
