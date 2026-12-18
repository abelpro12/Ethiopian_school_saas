import uuid
import secrets
from django.shortcuts import render, redirect
from django.contrib import messages


def public_admission_form_view(request):
    """
    Public-facing online admission form — no login required.
    Parents/guardians fill this form to apply for their child's admission.
    Supports gate locking: if admissions are locked, prospective parents can review
    the scheduled opening announcement and submit an inquiry/waitlist notification request.
    """
    from apps.students.models import StudentApplication, ApplicationStatus, AdmissionSetting, AdmissionInquiry
    from apps.tenants.models import School
    from apps.schools.models import SchoolContactMessage

    available_schools = School.objects.filter(is_active=True).order_by('name')

    if request.method == 'POST':
        action = request.POST.get('action', 'submit_application')
        school_code = request.POST.get('school_code', '').strip().upper()

        try:
            school = School.objects.get(code=school_code)
        except School.DoesNotExist:
            messages.error(request, f"No school found with code '{school_code}'. Please check the school code and try again.")
            return render(request, 'students/public_admission.html', {
                'form_data': request.POST,
                'available_schools': available_schools,
                'is_admission_locked': False,
            })

        setting = AdmissionSetting.get_for_school(school)

        # Handle Waitlist / Notification Inquiry Submission when Admissions Are Locked
        if action == 'submit_inquiry':
            parent_name = request.POST.get('parent_name', '').strip()
            phone_number = request.POST.get('phone_number', '').strip()
            email = request.POST.get('email', '').strip()
            student_name = request.POST.get('student_name', '').strip()
            grade_level = request.POST.get('grade_level', '9')
            message = request.POST.get('message', '').strip()

            if not parent_name or not phone_number:
                messages.error(request, "Please provide your name and phone number so we can notify you.")
                return render(request, 'students/public_admission.html', {
                    'selected_school': school,
                    'available_schools': available_schools,
                    'admission_setting': setting,
                    'is_admission_locked': not setting.is_currently_open(),
                    'form_data': request.POST,
                })

            try:
                grade_int = int(grade_level)
            except ValueError:
                grade_int = 9

            inquiry = AdmissionInquiry.objects.create(
                school=school,
                parent_name=parent_name,
                phone_number=phone_number,
                email=email or None,
                student_name=student_name or None,
                grade_level=grade_int,
                message=message or None,
            )

            # Also create SchoolContactMessage so it reaches the administration contact center
            contact_subject = f"Admission Waitlist Inquiry: Grade {grade_int} ({student_name or parent_name})"
            contact_body = (
                f"Prospective Student: {student_name or 'N/A'}\n"
                f"Target Grade: Grade {grade_int}\n"
                f"Parent/Guardian: {parent_name}\n"
                f"Phone: {phone_number}\n"
                f"Email: {email or 'N/A'}\n\n"
                f"Message / Notes:\n{message or 'Requested to be notified when admissions open.'}"
            )
            SchoolContactMessage.objects.create(
                school=school,
                sender_name=parent_name,
                phone_number=phone_number,
                email=email or None,
                subject=contact_subject,
                message=contact_body,
            )

            opening_notice = ""
            if setting and setting.opening_date:
                opening_notice = f" when admissions officially open on {setting.opening_date.strftime('%B %d, %Y')}."
            else:
                opening_notice = " as soon as admissions open."

            messages.success(
                request,
                f"Thank you, {parent_name}! Your admission inquiry for Grade {grade_int} at {school.name} has been received. "
                f"Our registrar office will notify you at {phone_number}{opening_notice}"
            )
            return redirect(f"{request.path}?school_code={school_code}&inquiry=success")

        # Standard Student Application Submission Gate Check
        if not setting.is_currently_open():
            messages.error(
                request,
                f"Admissions for {school.name} are currently locked. New applications cannot be submitted at this time. "
                f"You can submit an inquiry below to join the waitlist."
            )
            return render(request, 'students/public_admission.html', {
                'selected_school': school,
                'available_schools': available_schools,
                'admission_setting': setting,
                'is_admission_locked': True,
                'form_data': request.POST,
            })

        first_name = request.POST.get('first_name', '').strip()
        middle_name = request.POST.get('middle_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        gender = request.POST.get('gender', 'M')
        grade_level = request.POST.get('grade_level', '9')
        previous_school = request.POST.get('previous_school', '').strip()
        parent_name = request.POST.get('parent_name', '').strip()
        parent_phone = request.POST.get('parent_phone', '').strip()
        parent_email = request.POST.get('parent_email', '').strip()
        applicant_type = request.POST.get('applicant_type', 'new').strip()
        is_existing = (applicant_type == 'existing') or (request.POST.get('is_existing_student') in ['true', '1', 'on'])
        existing_id = request.POST.get('existing_student_id', '').strip()

        # Generate unique application number
        app_number = f"APP-{school_code}-{secrets.randbelow(90000) + 10000}"
        while StudentApplication.objects.filter(application_number=app_number).exists():
            app_number = f"APP-{school_code}-{secrets.randbelow(90000) + 10000}"

        app = StudentApplication.objects.create(
            school=school,
            application_number=app_number,
            first_name=first_name,
            middle_name=middle_name,
            last_name=last_name,
            gender=gender,
            grade_level=int(grade_level),
            previous_school=previous_school or None,
            parent_name=parent_name or None,
            parent_phone=parent_phone or None,
            parent_email=parent_email or None,
            is_existing_student=is_existing,
            existing_student_id=existing_id or None,
            status=ApplicationStatus.PENDING,
        )

        # Automatically allocate staggered admission arrival slot to eliminate campus wait lines
        from apps.students.services_admission import auto_assign_admission_slot
        slot_res = auto_assign_admission_slot(app, request=request)

        slot_info = ""
        if app.appointment_date:
            slot_info = f" Your campus verification appointment is scheduled for {app.appointment_date.strftime('%b %d, %Y')} ({app.appointment_time_slot}) with Queue Token {app.queue_token}."

        messages.success(request, f"Application submitted successfully! Your application number is: {app_number}.{slot_info}")
        return redirect(f'/admission/apply/status/?app_number={app_number}')

    initial_code = request.GET.get('school', request.GET.get('school_code', '')).strip().upper()
    if not initial_code:
        school_obj = getattr(request, 'school', None) or getattr(request, 'tenant', None)
        if school_obj and hasattr(school_obj, 'code'):
            initial_code = school_obj.code

    selected_school = School.objects.filter(code=initial_code).first() if initial_code else None
    if not selected_school and available_schools.count() == 1:
        selected_school = available_schools.first()
    elif not selected_school and available_schools.filter(code='SEA').exists():
        selected_school = available_schools.filter(code='SEA').first()

    admission_setting = None
    is_admission_locked = False
    if selected_school:
        admission_setting = AdmissionSetting.get_for_school(selected_school)
        is_admission_locked = not admission_setting.is_currently_open()

    form_data = {
        'school_code': selected_school.code if selected_school else initial_code,
        'gender': 'M',
        'grade_level': '9',
    }
    return render(request, 'students/public_admission.html', {
        'form_data': form_data,
        'selected_school': selected_school,
        'available_schools': available_schools,
        'admission_setting': admission_setting,
        'is_admission_locked': is_admission_locked,
    })


def public_admission_form_redirect(request):
    """Redirect after successful submission to avoid re-POST on refresh."""
    return render(request, 'students/public_admission.html')


def application_status_view(request):
    """
    Public application status check — no login required.
    Applicant enters their application number to see status.
    """
    app_number = request.GET.get('app_number', '').strip()
    application = None

    if app_number:
        from apps.students.models import StudentApplication
        try:
            application = StudentApplication.objects.get(application_number=app_number)
        except StudentApplication.DoesNotExist:
            messages.error(request, f"No application found with number '{app_number}'.")

    return render(request, 'students/application_status.html', {
        'application': application,
        'app_number': app_number,
    })
