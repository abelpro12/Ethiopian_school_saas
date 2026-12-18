import uuid
import datetime
from django.db import models
from apps.tenants.models import TenantAwareModel
from apps.accounts.models import User


class StudentStatus(models.TextChoices):
    APPLICANT = 'APPLICANT', 'Applicant'
    REGISTERED = 'REGISTERED', 'Registered'
    ENROLLED = 'ENROLLED', 'Enrolled'
    ACTIVE = 'ACTIVE', 'Active'
    PROMOTED = 'PROMOTED', 'Promoted'
    TRANSFERRED = 'TRANSFERRED', 'Transferred'
    GRADUATED = 'GRADUATED', 'Graduated'
    WITHDRAWN = 'WITHDRAWN', 'Withdrawn'
    SUSPENDED = 'SUSPENDED', 'Suspended'
    RETAINED = 'RETAINED', 'Retained (Repeating)'


class StudentProfile(TenantAwareModel):
    # Internal UUID primary key (never used as public business identifier)
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='student_profile')

    # Separate Non-PK Identifiers (Requirement 3)
    student_id = models.CharField(max_length=50)  # School-scoped ID e.g. AIA-STU-001
    admission_number = models.CharField(max_length=50, blank=True, null=True)  # e.g. ADM-2016-042
    roll_number = models.CharField(max_length=50, blank=True, null=True)  # e.g. 12
    national_id = models.CharField(max_length=100, blank=True, null=True)  # e.g. ETH-NAT-98765
    previous_school_id = models.CharField(max_length=100, blank=True, null=True)  # e.g. OLD-SCH-101

    first_name = models.CharField(max_length=100)
    middle_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    
    # Ethiopian Amharic Name fields
    amharic_first_name = models.CharField(max_length=100, blank=True, null=True)
    amharic_last_name = models.CharField(max_length=100, blank=True, null=True)
    amharic_name = models.CharField(max_length=200, blank=True, null=True)

    gender = models.CharField(max_length=10, choices=[('M', 'Male'), ('F', 'Female')])
    date_of_birth = models.DateField(blank=True, null=True)
    ethiopian_birth_date = models.CharField(max_length=50, blank=True, null=True)
    photo = models.ImageField(upload_to='student_photos/', blank=True, null=True)
    thumbnail = models.ImageField(upload_to='student_photos/thumbnails/', blank=True, null=True)
    phone = models.CharField(max_length=50, blank=True, null=True)
    address = models.TextField(blank=True, null=True)

    # Ethiopian Administrative Location Hierarchy
    region = models.CharField(max_length=100, blank=True, null=True)
    zone = models.CharField(max_length=100, blank=True, null=True)
    woreda = models.CharField(max_length=100, blank=True, null=True)
    city = models.CharField(max_length=100, blank=True, null=True)
    subcity = models.CharField(max_length=100, blank=True, null=True)
    kebele = models.CharField(max_length=100, blank=True, null=True)

    emergency_contact = models.CharField(max_length=100, blank=True, null=True)
    status = models.CharField(max_length=20, choices=StudentStatus.choices, default=StudentStatus.ACTIVE)

    class Meta:
        unique_together = ('school', 'student_id')

    @classmethod
    def generate_next_student_id(cls, school):
        """
        Generates the next sequential Student ID for a school.
        Format: <SCHOOL_CODE>-STU-<NUMBER:04d> e.g. AIA-STU-0042
        """
        if not school:
            return "STU-0001"
        code = school.code.upper().strip() if school.code else "SCH"
        count = cls.objects.filter(school=school).count() + 1
        candidate = f"{code}-STU-{count:04d}"
        while cls.objects.filter(school=school, student_id=candidate).exists():
            count += 1
            candidate = f"{code}-STU-{count:04d}"
        return candidate

    @property
    def latest_enrollment(self):
        if hasattr(self, '_prefetched_objects_cache') and 'enrollments' in self._prefetched_objects_cache:
            enrollments = list(self.enrollments.all())
            if enrollments:
                import datetime
                return sorted(
                    enrollments,
                    key=lambda e: (
                        getattr(e.academic_year, 'gregorian_start_date', None) or datetime.date.min,
                        getattr(e.grade, 'level', 0) if e.grade else 0,
                        getattr(e, 'id', 0)
                    ),
                    reverse=True
                )[0]
            return None
        return self.enrollments.order_by('-academic_year__gregorian_start_date', '-grade__level', '-id').first()

    @property
    def full_name(self):
        parts = [self.first_name, self.middle_name, self.last_name]
        return " ".join(p.strip() for p in parts if p and p.strip())

    @property
    def primary_guardian(self):
        if hasattr(self, '_prefetched_objects_cache') and 'guardianships' in self._prefetched_objects_cache:
            guardianships = list(self.guardianships.all())
            if guardianships:
                for g in guardianships:
                    if getattr(g, 'is_primary', False) and getattr(g, 'parent', None):
                        return g.parent
                if getattr(guardianships[0], 'parent', None):
                    return guardianships[0].parent
        rel = self.guardianships.select_related('parent__user').first()
        if rel and rel.parent:
            return rel.parent
        from apps.parents.models import ParentProfile
        parent_username = f"p_{self.student_id.lower()}"
        return ParentProfile.objects.filter(school=self.school, user__username=parent_username).first()

    def __str__(self):
        return f"{self.full_name} ({self.student_id})"


class StudentPhotoHistory(TenantAwareModel):
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name='photo_history')
    photo = models.ImageField(upload_to='student_photos/history/')
    thumbnail = models.ImageField(upload_to='student_photos/thumbnails/', blank=True, null=True)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"Photo History for {self.student.full_name} ({self.uploaded_at.strftime('%Y-%m-%d')})"


class StudentDemographics(TenantAwareModel):
    student = models.OneToOneField(StudentProfile, on_delete=models.CASCADE, related_name='demographics')
    gender_identity = models.CharField(max_length=50, blank=True, null=True)
    custom_demographics = models.JSONField(default=dict)

    def __str__(self):
        return f"Demographics for {self.student.full_name}"


class ApplicationStatus(models.TextChoices):
    PENDING = 'PENDING', 'Pending Review'
    ACCEPTED = 'ACCEPTED', 'Accepted'
    REJECTED = 'REJECTED', 'Rejected'
    REGISTERED = 'REGISTERED', 'Registered into School'


class AdmissionAppointmentStatus(models.TextChoices):
    SCHEDULED = 'SCHEDULED', 'Appointment Scheduled'
    CONFIRMED = 'CONFIRMED', 'Confirmed by Parent'
    COMPLETED = 'COMPLETED', 'Verification Completed'
    RESCHEDULED = 'RESCHEDULED', 'Rescheduled'
    NO_SHOW = 'NO_SHOW', 'No Show'


class StudentApplication(TenantAwareModel):
    application_number = models.CharField(max_length=50, unique=True)
    first_name = models.CharField(max_length=100)
    middle_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    gender = models.CharField(max_length=10, choices=[('M', 'Male'), ('F', 'Female')])
    grade_level = models.IntegerField(default=9)
    previous_school = models.CharField(max_length=200, blank=True, null=True)
    
    # Parent & Student Type
    parent_name = models.CharField(max_length=150, blank=True, null=True)
    parent_phone = models.CharField(max_length=50, blank=True, null=True)
    parent_email = models.EmailField(blank=True, null=True)
    is_existing_student = models.BooleanField(default=False, help_text="True if student is re-registering for new academic year")
    existing_student_id = models.CharField(max_length=50, blank=True, null=True)

    # Campus Admission Visit Appointment Scheduling
    appointment_date = models.DateField(blank=True, null=True)
    appointment_time_slot = models.CharField(max_length=50, blank=True, null=True, help_text="e.g. 08:30 AM - 10:00 AM")
    queue_token = models.CharField(max_length=30, blank=True, null=True, help_text="e.g. ADM-042")
    assigned_station = models.CharField(max_length=100, blank=True, null=True, default="Registrar Office - Desk 1")
    appointment_status = models.CharField(max_length=30, choices=AdmissionAppointmentStatus.choices, default=AdmissionAppointmentStatus.SCHEDULED)
    appointment_notification_sent = models.DateTimeField(blank=True, null=True)
    required_documents = models.TextField(
        blank=True, 
        null=True, 
        default="1. Original Birth Certificate & Copy\n2. Previous Semester Report Card / Transfer Slip\n3. Kebele ID / Passport of Parent\n4. Two Passport-Size Photos"
    )

    status = models.CharField(max_length=20, choices=ApplicationStatus.choices, default=ApplicationStatus.PENDING)
    reviewed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def appointment_date_ethiopian(self):
        if not self.appointment_date:
            return ""
        try:
            from apps.academics.ethiopian_date import format_ethiopian_date
            return format_ethiopian_date(self.appointment_date) or ""
        except Exception:
            return ""

    def __str__(self):
        return f"Application {self.application_number}: {self.first_name} {self.last_name} ({self.status})"


class AdmissionSetting(TenantAwareModel):
    """
    School-level gate control for online student admission.
    Enables schools to lock/close admissions until an official opening date,
    enforce application deadlines, and display custom announcements and waitlist forms.
    """
    is_open = models.BooleanField(
        default=True,
        help_text="Master lock switch. If False, online admission is locked and no new applications are accepted."
    )
    opening_date = models.DateField(
        null=True, blank=True,
        help_text="Scheduled date when admissions will officially open."
    )
    closing_date = models.DateField(
        null=True, blank=True,
        help_text="Deadline after which admissions automatically lock."
    )
    target_academic_year = models.ForeignKey(
        'academics.AcademicYear',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='admission_settings',
        help_text="Target academic year for incoming applications (e.g. 2019 E.C.)"
    )
    locked_title = models.CharField(
        max_length=255,
        default="Student Admissions Are Currently Closed",
        help_text="Headline displayed to prospective parents when admissions are locked."
    )
    locked_message = models.TextField(
        blank=True,
        default="Online student admission for the upcoming academic year is currently closed. Please check back when admissions open or submit an inquiry below to join our notification list.",
        help_text="Announcement message shown on the public admissions page when locked."
    )
    allow_inquiries_when_locked = models.BooleanField(
        default=True,
        help_text="Allow prospective parents to submit an inquiry/waitlist request when locked."
    )
    contact_phone = models.CharField(max_length=50, blank=True, null=True, help_text="Direct phone number for the admissions office")
    contact_email = models.EmailField(blank=True, null=True, help_text="Admissions office email address")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Admission Setting"
        verbose_name_plural = "Admission Settings"

    def is_currently_open(self):
        """
        Determines if admissions are active and accepting applications.
        If is_open is False, admissions are locked.
        If opening_date is in the future, admissions are locked until that date.
        If closing_date is in the past, admissions are locked.
        """
        if not self.is_open:
            return False
        today = datetime.date.today()
        if self.opening_date and today < self.opening_date:
            return False
        if self.closing_date and today > self.closing_date:
            return False
        return True

    @property
    def lock_status_display(self):
        """Returns human-friendly status description."""
        if not self.is_open:
            return "Locked (Manually Closed)"
        today = datetime.date.today()
        if self.opening_date and today < self.opening_date:
            return f"Locked (Opens on {self.opening_date.strftime('%b %d, %Y')})"
        if self.closing_date and today > self.closing_date:
            return f"Closed (Deadline Passed on {self.closing_date.strftime('%b %d, %Y')})"
        return "Open (Accepting Applications)"

    @property
    def opening_date_ethiopian(self):
        if not self.opening_date:
            return ""
        try:
            from apps.academics.ethiopian_date import format_ethiopian_date
            return format_ethiopian_date(self.opening_date) or ""
        except Exception:
            return ""

    @property
    def closing_date_ethiopian(self):
        if not self.closing_date:
            return ""
        try:
            from apps.academics.ethiopian_date import format_ethiopian_date
            return format_ethiopian_date(self.closing_date) or ""
        except Exception:
            return ""

    @classmethod
    def get_for_school(cls, school):
        if not school:
            return None
        setting, _ = cls.objects.get_or_create(
            school=school,
            defaults={
                'is_open': True,
                'locked_title': f"{school.name} Admissions Currently Closed",
                'locked_message': f"Student admissions for {school.name} are currently closed. Applications for the upcoming academic year will open soon. Please submit your contact details below to receive an SMS/email notification when applications go live.",
                'contact_phone': getattr(school, 'phone', None) or "",
                'contact_email': getattr(school, 'email', None) or "",
            }
        )
        return setting


class AdmissionInquiry(TenantAwareModel):
    """
    Prospective student/parent inquiries received while admissions are locked or in progress.
    Acts as a waitlist and proactive lead pipeline for the school registrar.
    """
    parent_name = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=50)
    email = models.EmailField(blank=True, null=True)
    student_name = models.CharField(max_length=150, blank=True, null=True)
    grade_level = models.IntegerField(default=9)
    message = models.TextField(blank=True, null=True)
    is_notified = models.BooleanField(default=False, help_text="Marked as notified when admissions open")
    notified_at = models.DateTimeField(blank=True, null=True, help_text="Timestamp when notification SMS/Email was sent")
    notification_channel = models.CharField(max_length=50, blank=True, null=True, default='SMS', help_text="Dispatch channels used (e.g. SMS, EMAIL, SMS+EMAIL)")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Inquiry from {self.parent_name} ({self.phone_number}) - Grade {self.grade_level}"


# --- Student Clearance & Withdrawal System (Priority 2) ---

class WithdrawalReason(models.TextChoices):
    TRANSFER = 'TRANSFER', 'Transfer to Another School'
    RELOCATION = 'RELOCATION', 'Family Relocation / Moving'
    FINANCIAL = 'FINANCIAL', 'Financial Reasons'
    MEDICAL = 'MEDICAL', 'Health / Medical Reasons'
    GRADUATION = 'GRADUATION', 'Graduation / Completed Studies'
    PERSONAL = 'PERSONAL', 'Personal / Family Reasons'
    DISCIPLINARY = 'DISCIPLINARY', 'Disciplinary Expulsion'
    OTHER = 'OTHER', 'Other'


class WithdrawalType(TenantAwareModel):
    """
    Admin-configurable withdrawal types (Requirement 3).
    Allows school administrators / Miss Helen to customize withdrawal categories,
    required clearance departments, required documentation, and approval flows.
    """
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=50, blank=True, null=True)
    description = models.TextField(blank=True, null=True)
    required_clearance_steps = models.JSONField(
        default=list,
        blank=True,
        help_text="List of required clearance modules e.g. ['library', 'finance', 'academic', 'property']"
    )
    required_documents = models.JSONField(
        default=list,
        blank=True,
        help_text="Required documents e.g. ['Parent ID Copy', 'Transfer Request Letter', 'Payment Receipt']"
    )
    requires_principal_approval = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('school', 'name')
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.school.name})"

    @classmethod
    def get_or_create_defaults(cls, school):
        default_items = [
            ("Transfer to Another School", "TRANSFER", ["library", "finance", "academic", "property"], ["Transfer Request Letter", "Parent ID"]),
            ("Family Relocation / Moving", "RELOCATION", ["library", "finance", "academic", "property"], ["Proof of Relocation"]),
            ("Graduation / Completed Studies", "GRADUATION", ["library", "finance", "academic", "property"], ["Clearance Slip"]),
            ("Financial Reasons", "FINANCIAL", ["library", "finance", "academic", "property"], ["Fee Settlement Slip"]),
            ("Health / Medical Reasons", "MEDICAL", ["library", "finance", "academic", "property"], ["Medical Certificate"]),
            ("Personal / Family Reasons", "PERSONAL", ["library", "finance", "academic", "property"], ["Parent Letter"]),
            ("Disciplinary Expulsion", "DISCIPLINARY", ["library", "finance", "academic", "property"], ["Disciplinary Committee Report"]),
            ("Other", "OTHER", ["library", "finance", "academic", "property"], []),
        ]
        created = []
        for name, code, steps, docs in default_items:
            obj, _ = cls.objects.get_or_create(
                school=school,
                name=name,
                defaults={
                    'code': code,
                    'required_clearance_steps': steps,
                    'required_documents': docs,
                    'requires_principal_approval': True,
                    'is_active': True,
                }
            )
            created.append(obj)
        return created


class ClearanceStatus(models.TextChoices):
    INITIATED = 'INITIATED', 'Initiated (Pending Clearances)'
    UNDER_REVIEW = 'UNDER_REVIEW', 'Under Department Review'
    APPROVED = 'APPROVED', 'Fully Cleared & Approved'
    REJECTED = 'REJECTED', 'Clearance Rejected / Blocked'
    WITHDRAWN = 'WITHDRAWN', 'Official Withdrawal Finalized'


class StudentClearance(TenantAwareModel):
    student = models.ForeignKey('StudentProfile', on_delete=models.CASCADE, related_name='clearances')
    enrollment = models.ForeignKey('enrollment.StudentEnrollment', on_delete=models.SET_NULL, null=True, blank=True, related_name='clearances')
    academic_year = models.ForeignKey('academics.AcademicYear', on_delete=models.CASCADE, related_name='clearances')

    clearance_number = models.CharField(max_length=50)
    withdrawal_type = models.ForeignKey(
        WithdrawalType,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='clearances',
        help_text="Configurable withdrawal type"
    )
    withdrawal_reason = models.CharField(max_length=30, choices=WithdrawalReason.choices, default=WithdrawalReason.TRANSFER)
    reason_details = models.TextField(blank=True, null=True)
    destination_school = models.CharField(max_length=200, blank=True, null=True, help_text="Destination school transferred to")
    effective_date = models.DateField(default=datetime.date.today)

    status = models.CharField(max_length=30, choices=ClearanceStatus.choices, default=ClearanceStatus.INITIATED)

    # 1. Library Clearance (Book return check)
    library_cleared = models.BooleanField(default=False)
    library_cleared_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='cleared_library_clearances')
    library_cleared_at = models.DateTimeField(null=True, blank=True)
    library_remarks = models.TextField(blank=True, null=True)

    # 2. Finance Clearance (Fee & invoice balance settlement)
    finance_cleared = models.BooleanField(default=False)
    finance_cleared_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='cleared_finance_clearances')
    finance_cleared_at = models.DateTimeField(null=True, blank=True)
    outstanding_balance = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    finance_remarks = models.TextField(blank=True, null=True)

    # 3. Class Teacher / Academic Clearance (Textbooks, lockers, grades submitted)
    academic_cleared = models.BooleanField(default=False)
    academic_cleared_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='cleared_academic_clearances')
    academic_cleared_at = models.DateTimeField(null=True, blank=True)
    academic_remarks = models.TextField(blank=True, null=True)

    # 4. Property & Sports Store Clearance (Uniforms, athletic gear, laboratory items)
    property_cleared = models.BooleanField(default=False)
    property_cleared_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='cleared_property_clearances')
    property_cleared_at = models.DateTimeField(null=True, blank=True)
    property_remarks = models.TextField(blank=True, null=True)

    # 5. Final Registrar / Principal Approval
    final_approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_final_clearances')
    final_approved_at = models.DateTimeField(null=True, blank=True)
    final_remarks = models.TextField(blank=True, null=True)

    # Certificate Tracking
    certificate_issued = models.BooleanField(default=False)
    certificate_number = models.CharField(max_length=50, blank=True, null=True)
    certificate_issued_at = models.DateTimeField(null=True, blank=True)

    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='initiated_clearances')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('school', 'clearance_number')
        ordering = ['-created_at']

    @classmethod
    def generate_next_clearance_number(cls, school):
        if not school:
            return "CLR-0001"
        code = school.code.upper().strip() if school.code else "SCH"
        year = datetime.date.today().year
        count = cls.objects.filter(school=school).count() + 1
        candidate = f"{code}-CLR-{year}-{count:04d}"
        while cls.objects.filter(school=school, clearance_number=candidate).exists():
            count += 1
            candidate = f"{code}-CLR-{year}-{count:04d}"
        return candidate

    @property
    def all_departments_cleared(self):
        return self.library_cleared and self.finance_cleared and self.academic_cleared and self.property_cleared

    @property
    def cleared_departments_count(self):
        return sum([self.library_cleared, self.finance_cleared, self.academic_cleared, self.property_cleared])

    @property
    def withdrawal_type_display(self):
        if self.withdrawal_type:
            return self.withdrawal_type.name
        return self.get_withdrawal_reason_display()

    def __str__(self):
        return f"{self.clearance_number} - {self.student.full_name} ({self.get_status_display()})"
