import datetime
from django.utils import timezone
from django.conf import settings
from django.core.mail import send_mail
from apps.students.models import StudentApplication, AdmissionAppointmentStatus
from apps.notifications.services import NotificationService
from apps.academics.ethiopian_date import gregorian_to_ethiopian

ADMISSION_SLOTS = [
    "08:30 AM - 10:00 AM (Morning Slot 1)",
    "10:00 AM - 11:30 AM (Morning Slot 2)",
    "01:30 PM - 03:00 PM (Afternoon Slot 1)",
    "03:00 PM - 04:30 PM (Afternoon Slot 2)",
]


def schedule_admission_appointment(
    application: StudentApplication,
    appointment_date: datetime.date,
    appointment_time_slot: str,
    assigned_station: str = None,
    required_documents: str = None,
    request = None
) -> dict:
    """
    Schedules an in-person admission / re-registration verification appointment
    and dispatches multi-channel confirmation (SMS & Email) with document checklist.
    """
    school = application.school
    school_code = school.code if school else "SCH"

    # Generate sequential token if missing
    if not application.queue_token:
        count_for_day = StudentApplication.objects.filter(
            school=school,
            appointment_date=appointment_date
        ).count()
        application.queue_token = f"TK-{school_code}-{count_for_day + 1:03d}"

    application.appointment_date = appointment_date
    application.appointment_time_slot = appointment_time_slot
    if assigned_station:
        application.assigned_station = assigned_station
    if required_documents:
        application.required_documents = required_documents
    application.appointment_status = AdmissionAppointmentStatus.SCHEDULED
    application.appointment_notification_sent = timezone.now()
    application.save()

    # Dispatch notification
    notifications = dispatch_admission_appointment_notifications(application, request=request)

    return {
        'success': True,
        'application': application,
        'token': application.queue_token,
        'notifications': notifications
    }


def auto_assign_admission_slot(application: StudentApplication, start_date: datetime.date = None, max_per_slot: int = 20, request = None) -> dict:
    """
    Intelligently staggers campus visits by finding the next available slot
    with under max_per_slot scheduled families to prevent congestion.
    """
    school = application.school
    cur_date = start_date or (datetime.date.today() + datetime.timedelta(days=1))

    # Stagger across the next 14 days, skipping Sundays
    for day_offset in range(14):
        candidate_date = cur_date + datetime.timedelta(days=day_offset)
        if candidate_date.weekday() == 6:  # Skip Sunday
            continue

        for slot in ADMISSION_SLOTS:
            slot_count = StudentApplication.objects.filter(
                school=school,
                appointment_date=candidate_date,
                appointment_time_slot=slot
            ).count()

            if slot_count < max_per_slot:
                station = f"Admissions Hall — Desk {(slot_count % 3) + 1}"
                return schedule_admission_appointment(
                    application=application,
                    appointment_date=candidate_date,
                    appointment_time_slot=slot,
                    assigned_station=station,
                    request=request
                )

    # Fallback to tomorrow first slot
    return schedule_admission_appointment(
        application=application,
        appointment_date=cur_date,
        appointment_time_slot=ADMISSION_SLOTS[0],
        request=request
    )


def dispatch_admission_appointment_notifications(application: StudentApplication, request=None) -> dict:
    """Dispatches multi-channel arrival pass (Email & SMS) to the parent."""
    school = application.school
    school_name = school.name if school else "Seattle Academy"
    date_str = application.appointment_date.strftime('%A, %B %d, %Y') if application.appointment_date else "Scheduled Date"
    
    # Ethiopian calendar conversion
    eth_date_str = ""
    if application.appointment_date and application.appointment_date_ethiopian:
        eth_date_str = f" ({application.appointment_date_ethiopian})"

    student_type = "Re-Registration" if application.is_existing_student else "New Student Admission"
    email_sent = False
    sms_sent = False

    # 1. Email Notification to Parent
    if application.parent_email:
        subject = f"Admission Appointment Pass: {application.first_name} {application.last_name} — {school_name}"
        body = (
            f"Dear {application.parent_name or 'Parent/Guardian'},\n\n"
            f"Your {student_type} appointment for {application.first_name} {application.last_name} (Grade {application.grade_level}) at {school_name} has been scheduled.\n\n"
            f"Arrival Pass Details:\n"
            f"• Queue Token: {application.queue_token}\n"
            f"• Date: {date_str}{eth_date_str}\n"
            f"• Time Window: {application.appointment_time_slot}\n"
            f"• Station / Desk: {application.assigned_station}\n\n"
            f"Required Documents Checklist:\n"
            f"{application.required_documents or 'Original identification & previous report cards'}\n\n"
            f"To ensure smooth campus admission without long queues, please arrive during your designated arrival window.\n\n"
            f"Best regards,\n"
            f"Office of the Registrar\n"
            f"{school_name}"
        )
        try:
            send_mail(
                subject,
                body,
                getattr(settings, 'DEFAULT_FROM_EMAIL', 'admissions@seattleacademy.edu.et'),
                [application.parent_email],
                fail_silently=True
            )
            email_sent = True
        except Exception:
            email_sent = False

    # 2. SMS Notification to Parent's Phone
    if application.parent_phone:
        sms_text = (
            f"Dear Parent, {student_type} for {application.first_name} at {school_name} is on {date_str}. "
            f"Slot: {application.appointment_time_slot}. Token: {application.queue_token}. "
            f"Station: {application.assigned_station}. Please bring Kebele ID & previous report card."
        )
        try:
            sms_provider = NotificationService.get_sms_provider()
            sms_sent = sms_provider.send_sms(application.parent_phone, sms_text)
        except Exception:
            sms_sent = False

    return {'email_sent': email_sent, 'sms_sent': sms_sent}


def dispatch_waitlist_inquiry_notification(inquiry, request=None) -> dict:
    """
    Dispatches automated opening notification to a waitlist parent via SMS and Email.
    Contains the direct online application link and admissions office contact.
    """
    from apps.students.models import AdmissionSetting
    from apps.notifications.services import NotificationService, EmailService

    school = inquiry.school
    school_name = getattr(school, 'name', 'School')
    school_code = getattr(school, 'code', 'SCH')
    setting = AdmissionSetting.get_for_school(school)

    # Build online application URL
    apply_path = f"/students/apply/?school_code={school_code}"
    if request:
        apply_url = request.build_absolute_uri(apply_path)
    else:
        subdomain = getattr(school, 'subdomain', 'app')
        apply_url = f"https://{subdomain}.localhost{apply_path}"

    contact_phone = (setting and setting.contact_phone) or getattr(school, 'phone', None) or "+251 937 381 801"
    contact_email = (setting and setting.contact_email) or getattr(school, 'email', None) or "admissions@seattleacademy.edu.et"

    student_label = f" for {inquiry.student_name}" if inquiry.student_name else ""
    grade_label = f"Grade {inquiry.grade_level}" if inquiry.grade_level > 0 else "Kindergarten"

    sms_sent = False
    email_sent = False
    channels = []

    # 1. SMS Dispatch to Parent Phone
    if inquiry.phone_number:
        sms_text = (
            f"[{school_name}] ADMISSIONS OPEN: Dear {inquiry.parent_name}, online admission for {grade_label}{student_label} "
            f"is now officially open! Apply online: {apply_url} Tel: {contact_phone}"
        )
        try:
            sms_provider = NotificationService.get_sms_provider()
            sms_sent = sms_provider.send_sms(inquiry.phone_number, sms_text)
            if sms_sent:
                channels.append('SMS')
        except Exception:
            sms_sent = False

    # 2. Email Dispatch to Parent Email
    if inquiry.email:
        subject = f"🎉 [{school_name}] Student Admissions Now Open — {grade_label}"
        body = (
            f"Dear {inquiry.parent_name},\n\n"
            f"Great news! Student admissions for {school_name} are now officially open.\n\n"
            f"As requested when you joined our waitlist, we are pleased to invite you to complete your child's online admission application for {grade_label}{student_label}.\n\n"
            f"📝 ONLINE APPLICATION LINK:\n"
            f"{apply_url}\n\n"
            f"⚡ AUTOMATIC CAMPUS APPOINTMENT ALLOCATION:\n"
            f"Submitting your form online automatically reserves your designated arrival window, queue token, and required documents checklist to ensure a fast, line-free visit to our campus.\n\n"
            f"📞 ADMISSIONS & REGISTRAR OFFICE:\n"
            f"• Phone: {contact_phone}\n"
            f"• Email: {contact_email}\n"
            f"• Campus: Addis Ababa, Ethiopia\n\n"
            f"We look forward to welcoming your family to {school_name}!\n\n"
            f"Best regards,\n"
            f"Admissions & Registrar Office\n"
            f"{school_name}"
        )
        try:
            email_sent = EmailService.send_email(inquiry.email, subject, body)
            if email_sent:
                channels.append('EMAIL')
        except Exception:
            email_sent = False

    # Update inquiry record
    inquiry.is_notified = True
    inquiry.notified_at = timezone.now()
    inquiry.notification_channel = "+".join(channels) if channels else 'SMS'
    inquiry.save()

    return {
        'sms_sent': sms_sent,
        'email_sent': email_sent,
        'channels': channels,
        'inquiry': inquiry
    }


def dispatch_all_waitlist_inquiries(school, request=None) -> dict:
    """
    Broadcasts admissions opening SMS and Email to ALL unnotified waitlist inquiries
    with one click.
    """
    from apps.students.models import AdmissionInquiry
    pending_inquiries = AdmissionInquiry.objects.filter(school=school, is_notified=False).order_by('created_at')

    total_pending = pending_inquiries.count()
    sms_success_count = 0
    email_success_count = 0
    notified_count = 0

    for inq in pending_inquiries:
        res = dispatch_waitlist_inquiry_notification(inq, request=request)
        if res.get('sms_sent'):
            sms_success_count += 1
        if res.get('email_sent'):
            email_success_count += 1
        notified_count += 1

    return {
        'total_pending': total_pending,
        'notified_count': notified_count,
        'sms_success_count': sms_success_count,
        'email_success_count': email_success_count,
    }
