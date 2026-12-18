import datetime
from django.utils import timezone
from django.conf import settings
from django.core.mail import send_mail
from apps.teachers.models import TeacherApplication, CandidateApplicationStatus, InterviewMode
from apps.video_calls.models import VideoMeeting, MeetingType, MeetingStatus
from apps.notifications.services import NotificationService
from apps.audit.services import AuditService


def schedule_teacher_interview(
    application: TeacherApplication,
    interview_date: datetime.date,
    interview_time: datetime.time,
    interview_mode: str = InterviewMode.IN_PERSON,
    interview_location: str = None,
    duration_minutes: int = 45,
    interviewer_notes: str = None,
    host_user = None,
    request = None
) -> dict:
    """
    Schedules an interview for a teacher candidate with either:
    1. IN_PERSON: Campus office / room directions
    2. VIDEO_CALL: Automatically provisions a VideoMeeting with a secure guest link
    Dispatches notifications via Email and SMS.
    """
    school = application.school
    host = host_user or getattr(request, 'user', None) or getattr(application, 'created_by', None)
    if not host or not getattr(host, 'pk', None):
        from apps.accounts.models import User
        host = User.objects.filter(school=school).first()

    application.interview_date = interview_date
    application.interview_time = interview_time
    application.interview_mode = interview_mode
    if interviewer_notes:
        application.interviewer_notes = interviewer_notes

    guest_link = None
    if interview_mode == InterviewMode.VIDEO_CALL:
        # Create or update video meeting room
        scheduled_start = timezone.make_aware(
            datetime.datetime.combine(interview_date, interview_time)
        ) if timezone.is_naive(datetime.datetime.combine(interview_date, interview_time)) else datetime.datetime.combine(interview_date, interview_time)

        meeting = application.video_meeting
        if not meeting:
            meeting = VideoMeeting.objects.create(
                school=school,
                title=f"Faculty Interview: {application.first_name} {application.last_name} ({application.vacancy.title})",
                description=f"Recruitment interview and demo lesson evaluation for candidate {application.first_name} {application.last_name}.",
                meeting_type=MeetingType.JOB_INTERVIEW,
                host=host,
                allow_guest_access=True,
                scheduled_start=scheduled_start,
                duration_minutes=duration_minutes,
                status=MeetingStatus.SCHEDULED
            )
            application.video_meeting = meeting
        else:
            meeting.scheduled_start = scheduled_start
            meeting.duration_minutes = duration_minutes
            meeting.allow_guest_access = True
            meeting.status = MeetingStatus.SCHEDULED
            meeting.save()

        guest_link = meeting.get_guest_url(request=request)
        application.guest_video_url = guest_link
        application.interview_location = "Online Virtual Video Meeting Room"
    else:
        # In-person campus interview
        loc = interview_location or "Main Campus Administration Building, Office 204"
        application.interview_location = loc
        application.guest_video_url = None

    # Upgrade status to INTERVIEW_SCHEDULED if not already OFFERED/ACCEPTED/REJECTED
    if application.status not in [CandidateApplicationStatus.OFFERED, CandidateApplicationStatus.ACCEPTED, CandidateApplicationStatus.REJECTED]:
        application.status = CandidateApplicationStatus.INTERVIEW_SCHEDULED
    application.interview_notification_sent = timezone.now()
    application.save()

    # Log audit event
    AuditService.log_action(
        school=school,
        user=host,
        action='SCHEDULE_TEACHER_INTERVIEW',
        object_type='TeacherApplication',
        object_id=str(application.id),
        details={
            'candidate': f"{application.first_name} {application.last_name}",
            'mode': interview_mode,
            'date': interview_date.isoformat(),
            'time': interview_time.strftime('%H:%M'),
            'location_or_url': guest_link or application.interview_location
        }
    )

    # Dispatch Notifications (Email & SMS)
    dispatch_results = dispatch_teacher_interview_notifications(application, request=request)

    return {
        'success': True,
        'application': application,
        'mode': interview_mode,
        'guest_url': guest_link,
        'notifications': dispatch_results
    }


def dispatch_teacher_interview_notifications(application: TeacherApplication, request=None) -> dict:
    """Dispatches multi-channel invitation (Email & SMS) to the candidate."""
    school = application.school
    school_name = school.name if school else "Seattle Academy"
    time_str = application.interview_time.strftime('%I:%M %p') if application.interview_time else "Morning"
    date_str = application.interview_date.strftime('%A, %B %d, %Y') if application.interview_date else "Scheduled Date"

    email_sent = False
    sms_sent = False

    # 1. Email Notification
    if application.email:
        subject = f"Interview Invitation: {application.vacancy.title} — {school_name}"
        if application.interview_mode == InterviewMode.VIDEO_CALL:
            body = (
                f"Dear {application.first_name} {application.last_name},\n\n"
                f"Thank you for applying for the position of '{application.vacancy.title}' at {school_name}.\n\n"
                f"We are pleased to invite you to an online video interview and demo lesson assessment.\n\n"
                f"Interview Details:\n"
                f"• Date: {date_str}\n"
                f"• Time: {time_str}\n"
                f"• Mode: Remote Online Video Call\n"
                f"• Direct Guest Video Link: {application.guest_video_url}\n\n"
                f"Note: You do not need an account or password to join. Simply click the link on your computer or mobile browser (Chrome/Safari) at the scheduled time.\n\n"
                f"We look forward to speaking with you.\n\n"
                f"Best regards,\n"
                f"Human Resources & Recruitment Committee\n"
                f"{school_name}"
            )
        else:
            body = (
                f"Dear {application.first_name} {application.last_name},\n\n"
                f"Thank you for applying for the position of '{application.vacancy.title}' at {school_name}.\n\n"
                f"We are pleased to invite you to an in-person campus interview and demo presentation.\n\n"
                f"Interview Details:\n"
                f"• Date: {date_str}\n"
                f"• Time: {time_str}\n"
                f"• Location: {application.interview_location}\n\n"
                f"Please bring original copies of your academic credentials and identification.\n\n"
                f"Best regards,\n"
                f"Human Resources & Recruitment Committee\n"
                f"{school_name}"
            )

        try:
            send_mail(
                subject,
                body,
                getattr(settings, 'DEFAULT_FROM_EMAIL', 'recruitment@seattleacademy.edu.et'),
                [application.email],
                fail_silently=True
            )
            email_sent = True
        except Exception:
            email_sent = False

    # 2. SMS Notification
    if application.phone:
        if application.interview_mode == InterviewMode.VIDEO_CALL:
            sms_text = f"Dear {application.first_name}, your video interview for {application.vacancy.title} at {school_name} is on {date_str} at {time_str}. Video link: {application.guest_video_url}"
        else:
            sms_text = f"Dear {application.first_name}, your interview for {application.vacancy.title} at {school_name} is on {date_str} at {time_str} ({application.interview_location})."

        try:
            sms_provider = NotificationService.get_sms_provider()
            sms_sent = sms_provider.send_sms(application.phone, sms_text)
        except Exception:
            sms_sent = False

    return {'email_sent': email_sent, 'sms_sent': sms_sent}
