"""
Central role definitions and access policy.

Every school page that is not meant for every logged-in user must be listed in
ROUTE_POLICY (exact URL name) or NAMESPACE_POLICY (whole URL namespace). The
RoleAccessMiddleware enforces it, and tests/security/test_role_access_policy.py
crawls every URL as every role to keep it that way.
"""
from apps.accounts.models import UserRole as R

SUPER_ADMIN = R.SUPER_ADMIN

# School leadership: full access inside their school.
ADMIN = frozenset({R.SUPER_ADMIN, R.SCHOOL_ADMIN, R.PRINCIPAL})

# Every school employee (no students, no parents).
STAFF = frozenset({
    R.SUPER_ADMIN, R.SCHOOL_ADMIN, R.PRINCIPAL, R.REGISTRAR, R.ACCOUNTANT,
    R.HR_MANAGER, R.LIBRARIAN, R.TEACHER,
})

ACADEMIC_STAFF = ADMIN | {R.TEACHER, R.REGISTRAR}
REGISTRY = ADMIN | {R.REGISTRAR}
FINANCE = ADMIN | {R.ACCOUNTANT}
HR = ADMIN | {R.HR_MANAGER}
LEARNERS = frozenset({R.STUDENT, R.PARENT})


def role_of(user):
    if not user or not user.is_authenticated:
        return None
    if user.is_superuser:
        return R.SUPER_ADMIN
    return getattr(user, 'role', None)


def has_role(user, allowed):
    role = role_of(user)
    return role is not None and (role == R.SUPER_ADMIN or role in allowed)


def is_staff_member(user):
    return has_role(user, STAFF)


def can_access_student(user, student, staff_roles=None):
    """True if `user` may see this student's personal records.

    Staff in `staff_roles` (default: academic staff) of the student's school, the
    student themself, and the student's linked guardians.
    """
    role = role_of(user)
    if role is None or student is None:
        return False
    if role == R.SUPER_ADMIN:
        return True
    if role in STAFF:
        allowed = ACADEMIC_STAFF if staff_roles is None else staff_roles
        return role in allowed and student.school_id == getattr(user, 'school_id', None)
    if role == R.STUDENT:
        return student.user_id == user.id
    if role == R.PARENT:
        from apps.parents.models import GuardianRelationship
        return GuardianRelationship.objects.filter(student=student, parent__user=user).exists()
    return False


# --- Web route policy (URL name -> roles allowed) ----------------------------
# Namespaces where only the listed roles may enter. Specific ROUTE_POLICY
# entries override these, and PUBLIC_ROUTES are never restricted.
NAMESPACE_POLICY = {
    'hr': HR,
    'assessments': ACADEMIC_STAFF,
    'attendance': ACADEMIC_STAFF,
    'communication': STAFF,
    'discipline': ADMIN | {R.TEACHER},
    'teachers': STAFF,
    'timetable': STAFF,
    'audit': ADMIN,
}

ROUTE_POLICY = {
    # Grade promotion / year-end
    'assessments:annual_dashboard': REGISTRY,
    'assessments:annual_review': REGISTRY,
    'assessments:execute_rollover': REGISTRY,
    'assessments:execute_all_rollovers': REGISTRY,
    'assessments:calculate_annual_results': REGISTRY,
    'assessments:calculate_all_annual_results': REGISTRY,
    'assessments:academic_command_center': ACADEMIC_STAFF,

    # Staff attendance is an HR concern
    'attendance:staff_attendance': HR,
    'attendance:staff_attendance_export': HR,

    # Messaging that costs money or touches every parent
    'communication:payment_reminders': FINANCE,
    'communication:trigger_payment_reminders': FINANCE,
    'communication:sync_telegram_bot_api': ACADEMIC_STAFF,
    'communication:sms_templates': ADMIN,

    # Teacher supervision & recruitment
    'teachers:rubrics_dashboard': ADMIN,
    'teachers:supervision_rubrics': ADMIN,
    'teachers:create_rubric_evaluation': ADMIN,
    'teachers:rubric_evaluation_detail': ADMIN | {R.TEACHER},
    'teachers:print_official_rubric_evaluation': ADMIN | {R.TEACHER},
    'teachers:vacancies_list': HR,
    'teachers:vacancy_detail': HR,
    'teachers:update_application_status': HR,
    'teachers:convert_candidate': HR,
    'teachers:onboarding_dashboard': HR,
    'teachers:update_stage': HR,
    'teachers:verify_document': HR,
    'teachers:management': ADMIN | {R.HR_MANAGER},
    'teachers:manage_departments': ADMIN,
    'teachers:workload_dashboard': ADMIN,
    'teachers:update_capacity': ADMIN,

    # Timetable editing (viewing/export stays STAFF)
    'timetable:manage': ADMIN,
    'timetable:auto_generate': ADMIN,
    'timetable:assign_slot': ADMIN,
    'timetable:move_or_swap_slot': ADMIN,
    'timetable:remove_slot': ADMIN,
    'timetable:toggle_slot_lock': ADMIN,
    'timetable:period_slots': ADMIN,
    'timetable:seed_sample': ADMIN,

    # Students: admissions, imports, clearance
    'students:admissions': REGISTRY,
    'students:review_application': REGISTRY,
    'students:bulk_import': REGISTRY,
    'students:bulk_import_template': REGISTRY,
    'students:lifecycle': REGISTRY,
    'students:withdrawal_types_list': REGISTRY,
    'students:at_risk': ACADEMIC_STAFF | {'COUNSELOR'},
    'students:admin_profile': STAFF,
    'students:clearance_initiate': REGISTRY,
    'students:clearance_finalize': REGISTRY,
    'students:clearance_certificate': REGISTRY,
    'students:clearance_dashboard': STAFF,
    'students:clearance_detail': STAFF,
    'students:clearance_sign': STAFF,

    # Reports & official records (per-student documents check ownership in the view)
    'alumni_reports': REGISTRY,
    'bulk_transcripts_pdf': REGISTRY,
    'export_alumni_list': REGISTRY,
    'bulk_historical_import': REGISTRY,
    'moe_export_excel': REGISTRY,
    'moe_report': REGISTRY,
    'official_transcript_preview': REGISTRY,

    # School administration pages
    'admin_dashboard': REGISTRY,
    'centralized_search_api': STAFF,
    'id_card_generator': REGISTRY,
    'manage_contact_messages': ADMIN,
    'subscriptions:billing': FINANCE,
    'subscriptions:initiate_payment': FINANCE,
    'teacher_portal': ADMIN | {R.TEACHER},
}

# Never restricted by role (public pages, webhooks, own-account pages).
PUBLIC_ROUTES = frozenset({
    'communication:telegram_webhook',
    'subscriptions:webhook',
    'subscriptions:payment_callback',
})


def allowed_roles_for(view_name):
    """Return the set of roles allowed for a URL name, or None if unrestricted."""
    if not view_name or view_name in PUBLIC_ROUTES:
        return None
    if view_name in ROUTE_POLICY:
        return ROUTE_POLICY[view_name]
    namespace = view_name.split(':', 1)[0] if ':' in view_name else None
    if namespace in NAMESPACE_POLICY:
        return NAMESPACE_POLICY[namespace]
    return None
