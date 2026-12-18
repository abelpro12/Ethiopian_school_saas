import logging
from celery import shared_task
from apps.accounts.models import User
from apps.tenants.models import School
from apps.accounts.utils import generate_account_setup_url
from apps.notifications.services import EmailService

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_student_invitation_task(self, school_id: str, student_user_id: str, base_url: str = None):
    """
    Celery task to asynchronously dispatch an account setup invitation email to an imported student.
    Asynchronous and retryable on network or transient mail relay errors.
    """
    try:
        school = School.objects.get(id=school_id)
        user = User.objects.get(id=student_user_id, school=school)

        if not user.email:
            logger.warning(f"Student invitation aborted: User '{user.username}' has no email configured.")
            return False

        if not base_url:
            from django.conf import settings
            base_url = getattr(settings, 'BASE_URL', None) or getattr(settings, 'PLATFORM_URL', None) or ''

        path = generate_account_setup_url(None, user)
        setup_url = f"{base_url.rstrip('/')}{path}" if base_url else path

        sent = EmailService.send_user_invitation_email(school, user, setup_url)
        return sent
    except (School.DoesNotExist, User.DoesNotExist) as e:
        logger.error(f"Cannot dispatch student invitation: Entity not found ({e})")
        return False
    except Exception as exc:
        logger.error(f"Error in send_student_invitation_task for user '{student_user_id}': {exc}")
        try:
            self.retry(exc=exc)
        except Exception:
            return False
