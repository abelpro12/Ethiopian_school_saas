import datetime
import logging
from decimal import Decimal
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone
from apps.finance.models import StudentInvoice, InvoiceStatus
from apps.notifications.services import NotificationService

logger = logging.getLogger(__name__)


def get_fee_warning_metrics(school):
    """
    Computes current overdue and upcoming due metrics for a school.
    """
    today = datetime.date.today()
    invoices = StudentInvoice.objects.filter(
        school=school,
        status__in=[InvoiceStatus.UNPAID, InvoiceStatus.OVERDUE, InvoiceStatus.PARTIALLY_PAID]
    )
    
    overdue_qs = invoices.filter(due_date__lt=today)
    due_soon_qs = invoices.filter(due_date__gte=today, due_date__lte=today + datetime.timedelta(days=5))

    overdue_count = overdue_qs.count()
    overdue_amount = sum(inv.remaining_balance for inv in overdue_qs)

    due_soon_count = due_soon_qs.count()
    due_soon_amount = sum(inv.remaining_balance for inv in due_soon_qs)

    total_unpaid_count = invoices.count()
    total_unpaid_amount = sum(inv.remaining_balance for inv in invoices)

    return {
        'overdue_count': overdue_count,
        'overdue_amount': overdue_amount,
        'due_soon_count': due_soon_count,
        'due_soon_amount': due_soon_amount,
        'total_unpaid_count': total_unpaid_count,
        'total_unpaid_amount': total_unpaid_amount,
    }


def send_payment_due_warnings(school, filter_type='OVERDUE', request=None):
    """
    Dispatches automated payment due and overdue reminder warnings to parents
    via SMS and Email for matching student invoices.
    """
    today = datetime.date.today()
    invoices = StudentInvoice.objects.filter(
        school=school,
        status__in=[InvoiceStatus.UNPAID, InvoiceStatus.OVERDUE, InvoiceStatus.PARTIALLY_PAID]
    ).select_related('student', 'academic_year')

    if filter_type == 'OVERDUE':
        target_invoices = invoices.filter(due_date__lt=today)
    elif filter_type == 'DUE_SOON':
        target_invoices = invoices.filter(due_date__gte=today, due_date__lte=today + datetime.timedelta(days=5))
    else:  # 'ALL_UNPAID'
        target_invoices = invoices

    sms_provider = NotificationService.get_sms_provider()
    sent_sms_count = 0
    sent_email_count = 0
    failed_count = 0
    recipients_log = []

    school_name = school.name if school else "EthioSchool"

    for inv in target_invoices:
        balance = inv.remaining_balance
        if balance <= 0:
            continue

        student = inv.student
        guardian = getattr(student, 'primary_guardian', None)
        
        # Parent phone resolution
        parent_phone = None
        if guardian:
            parent_phone = getattr(guardian, 'phone', None) or getattr(guardian.user, 'phone_number', None)
        if not parent_phone:
            parent_phone = student.phone or student.emergency_contact

        # Parent email resolution
        parent_email = None
        if guardian and getattr(guardian, 'user', None):
            parent_email = guardian.user.email
        if not parent_email and student.user:
            parent_email = student.user.email

        # Due date and days
        due_date_str = str(inv.due_date)
        ethiopian_due = inv.due_date_ethiopian
        pay_path = f"/finance/parent/pay/{inv.id}/"
        pay_url = request.build_absolute_uri(pay_path) if request else pay_path

        # Message formulation
        if inv.is_overdue:
            days_late = inv.days_overdue
            sms_text = (
                f"[{school_name}] OVERDUE PAYMENT NOTICE: Student {student.full_name} has an unpaid fee "
                f"of {balance:,.2f} ETB ({days_late} days past due: {ethiopian_due}). "
                f"Please pay online: {pay_url} or deposit to CBE/Telebirr to prevent service restrictions."
            )
            email_subject = f"Urgent: Overdue School Fee Notice - {student.full_name}"
        else:
            days_left = inv.days_until_due
            sms_text = (
                f"[{school_name}] FEE DUE REMINDER: Student {student.full_name} has a fee "
                f"of {balance:,.2f} ETB due in {days_left} day(s) on {ethiopian_due}. "
                f"Pay online: {pay_url}. Thank you."
            )
            email_subject = f"Payment Reminder: Fee Due Soon - {student.full_name}"

        # 1. Send SMS
        sms_sent = False
        if parent_phone:
            try:
                sms_sent = sms_provider.send_sms(parent_phone, sms_text)
                if sms_sent:
                    sent_sms_count += 1
            except Exception as e:
                logger.error(f"Failed to send fee reminder SMS to {parent_phone}: {e}")
                failed_count += 1

        # 2. Send Email
        email_sent = False
        if parent_email:
            try:
                email_body = (
                    f"Dear Parent / Guardian,\n\n"
                    f"This is an official notice regarding the tuition and academic fees for {student.full_name} "
                    f"({student.student_id}).\n\n"
                    f"Invoice Number: {inv.invoice_number}\n"
                    f"Outstanding Balance: {balance:,.2f} ETB\n"
                    f"Due Date: {inv.due_date} ({ethiopian_due})\n"
                    f"Status: {'OVERDUE (' + str(inv.days_overdue) + ' days late)' if inv.is_overdue else 'Due in ' + str(inv.days_until_due) + ' days'}\n\n"
                    f"You can settle this payment instantly via Telebirr, CBE Birr, or Chapa:\n"
                    f"{pay_url}\n\n"
                    f"If you have already deposited funds at a bank branch, please upload your deposit slip photo in the Parent Portal.\n\n"
                    f"Sincerely,\n"
                    f"Finance Office, {school_name}"
                )
                send_mail(
                    subject=email_subject,
                    message=email_body,
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[parent_email],
                    fail_silently=True
                )
                email_sent = True
                sent_email_count += 1
            except Exception as e:
                logger.error(f"Failed to send fee reminder email to {parent_email}: {e}")

        recipients_log.append({
            'student': student.full_name,
            'student_id': student.student_id,
            'balance': balance,
            'due_date': due_date_str,
            'ethiopian_due': ethiopian_due,
            'is_overdue': inv.is_overdue,
            'phone': parent_phone,
            'email': parent_email,
            'sms_sent': sms_sent,
            'email_sent': email_sent
        })

    return {
        'total_invoices': target_invoices.count(),
        'sent_sms_count': sent_sms_count,
        'sent_email_count': sent_email_count,
        'failed_count': failed_count,
        'recipients': recipients_log
    }
