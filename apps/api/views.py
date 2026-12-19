import logging
from rest_framework import viewsets, permissions, serializers, status, filters
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from drf_spectacular.utils import extend_schema, OpenApiResponse
from django.contrib.auth import authenticate, login, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.translation import gettext_lazy as _
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from rest_framework_simplejwt.settings import api_settings as jwt_settings
from rest_framework_simplejwt.utils import get_md5_hash_password

from apps.accounts.models import User
from apps.tenants.models import School
from apps.academics.models import AcademicYear, Grade, Section
from apps.students.models import StudentProfile
from apps.attendance.models import AttendanceRecord
from apps.assessments.models import StudentMark
from apps.finance.models import StudentInvoice
from .permissions import IsPasswordChangeCompleted, RoleScopedAccess
from core.permissions import roles as R
from apps.accounts import two_factor
from .serializers import (
    SchoolSerializer, AcademicYearSerializer, GradeSerializer, SectionSerializer,
    StudentProfileSerializer, AttendanceRecordSerializer, StudentMarkSerializer, StudentInvoiceSerializer,
    ApiLoginRequestSerializer, ApiChangePasswordRequestSerializer
)


class TenantScopedViewSet(viewsets.ModelViewSet):
    """Base ViewSet enforcing tenant isolation, role access and password rotation.

    read_roles / write_roles: staff roles allowed to read / modify.
    learner_lookup: ORM path from the model to StudentProfile ('' = the model is
    StudentProfile). When set, students and parents only see their own / their
    children's rows. When None the data is school-wide reference data.
    """
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeCompleted, RoleScopedAccess]
    read_roles = R.STAFF
    write_roles = R.ADMIN
    learner_lookup = None

    def get_queryset(self):
        user = self.request.user
        if not user or not user.is_authenticated:
            return self.queryset.none()

        if user.role == 'SUPER_ADMIN' or user.is_superuser:
            school = getattr(self.request, 'school', None) or getattr(user, 'school', None)
        else:
            school = getattr(user, 'school', None)

        if not school:
            return self.queryset.none()

        # Reject cross-tenant header spoofing explicitly with 403
        header_school_id = self.request.headers.get('X-School-ID')
        if header_school_id and user.role != 'SUPER_ADMIN' and not user.is_superuser:
            if str(header_school_id) != str(school.id):
                raise PermissionDenied("Cross-tenant access prohibited.")

        qs = self.queryset.filter(school=school)
        role = R.role_of(user)
        if role in R.LEARNERS and self.learner_lookup is not None:
            prefix = f"{self.learner_lookup}__" if self.learner_lookup else ""
            if role == 'STUDENT':
                return qs.filter(**{f"{prefix}user": user})
            return qs.filter(**{f"{prefix}guardianships__parent__user": user}).distinct()
        return qs

    def perform_create(self, serializer):
        user = self.request.user
        if user.role == 'SUPER_ADMIN' or user.is_superuser:
            school = getattr(self.request, 'school', None) or getattr(user, 'school', None)
        else:
            school = getattr(user, 'school', None)

        if not school:
            raise PermissionDenied("No active school tenant context.")

        header_school_id = self.request.headers.get('X-School-ID')
        if header_school_id and user.role != 'SUPER_ADMIN' and not user.is_superuser:
            if str(header_school_id) != str(school.id):
                raise PermissionDenied("Cross-tenant access prohibited.")

        serializer.save(school=school, **self.extra_save_kwargs())

    def extra_save_kwargs(self):
        """Extra fields set server-side on create/update (e.g. entered_by)."""
        return {}

    def perform_update(self, serializer):
        user = self.request.user
        instance = serializer.instance
        if user.role != 'SUPER_ADMIN' and not user.is_superuser:
            if getattr(instance, 'school_id', None) != getattr(user, 'school_id', None):
                raise PermissionDenied("Cross-tenant modification prohibited.")
        serializer.save(**self.extra_save_kwargs())

    def perform_destroy(self, instance):
        user = self.request.user
        if user.role != 'SUPER_ADMIN' and not user.is_superuser:
            if getattr(instance, 'school_id', None) != getattr(user, 'school_id', None):
                raise PermissionDenied("Cross-tenant deletion prohibited.")
        instance.delete()


class SchoolViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = School.objects.all().order_by('name')
    serializer_class = SchoolSerializer
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeCompleted]

    def get_queryset(self):
        if self.request.user.role == 'SUPER_ADMIN':
            return School.objects.all().order_by('name')
        return School.objects.filter(id=self.request.user.school_id).order_by('name')


class AcademicYearViewSet(TenantScopedViewSet):
    read_roles = R.STAFF | R.LEARNERS
    queryset = AcademicYear.objects.all().order_by('-gregorian_start_date', 'id')
    serializer_class = AcademicYearSerializer


class GradeViewSet(TenantScopedViewSet):
    read_roles = R.STAFF | R.LEARNERS
    queryset = Grade.objects.all().order_by('level', 'id')
    serializer_class = GradeSerializer


class SectionViewSet(TenantScopedViewSet):
    read_roles = R.STAFF | R.LEARNERS
    queryset = Section.objects.all().order_by('name', 'id')
    serializer_class = SectionSerializer


class StudentProfileViewSet(TenantScopedViewSet):
    read_roles = R.STAFF | R.LEARNERS
    write_roles = R.REGISTRY
    learner_lookup = ''  # the student record itself
    queryset = StudentProfile.objects.all().order_by('id')
    serializer_class = StudentProfileSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ['first_name', 'last_name', 'middle_name', 'student_id']

    def get_queryset(self):
        qs = super().get_queryset()
        student_id = self.request.query_params.get('student_id')
        if student_id:
            qs = qs.filter(student_id=student_id)
        return qs


class AttendanceRecordViewSet(TenantScopedViewSet):
    read_roles = R.ACADEMIC_STAFF | R.LEARNERS
    write_roles = R.ACADEMIC_STAFF
    learner_lookup = 'student'
    queryset = AttendanceRecord.objects.all().order_by('-date', 'id')
    serializer_class = AttendanceRecordSerializer


class StudentMarkViewSet(TenantScopedViewSet):
    """
    Marks. Writes follow the same rules as the web mark-entry page:
    locked terms block everyone; admin lock rules block non-admins; teachers
    only touch their assigned section+subject and cannot approve/publish or
    edit approved/published marks; every change is audit-logged.
    """
    read_roles = R.ACADEMIC_STAFF | R.LEARNERS
    write_roles = R.ACADEMIC_STAFF
    learner_lookup = 'enrollment__student'
    queryset = StudentMark.objects.all().order_by('id')
    serializer_class = StudentMarkSerializer

    FINAL_STATUSES = ('APPROVED', 'PUBLISHED', 'LOCKED')
    STAFF_ALLOWED_STATUSES = ('DRAFT', 'SUBMITTED')

    def extra_save_kwargs(self):
        return {'entered_by': self.request.user}

    def _is_admin(self):
        return R.has_role(self.request.user, R.ADMIN)

    def _check_write(self, enrollment, component, new_status=None, instance=None):
        from apps.academics.models import PeriodStatus
        from apps.assessments.models import MarkEntryLock
        from apps.teachers.models import TeacherAssignment

        user = self.request.user
        period = getattr(component, 'period', None)
        if period and getattr(period, 'status', None) in (PeriodStatus.LOCKED, PeriodStatus.CLOSED, PeriodStatus.ARCHIVED):
            raise PermissionDenied(f"Term '{period.name}' is {period.status.lower()}; marks cannot be changed.")
        if self._is_admin():
            return
        if instance is not None and instance.status in self.FINAL_STATUSES:
            raise PermissionDenied('This mark is already approved or published; ask school leadership to change it.')
        if new_status and new_status not in self.STAFF_ALLOWED_STATUSES:
            raise PermissionDenied('Only school leadership can approve, publish or lock marks.')
        if R.role_of(user) == 'TEACHER':
            assigned = TeacherAssignment.objects.filter(
                school_id=enrollment.school_id, teacher__user=user, section_id=enrollment.section_id,
                subject_id=component.subject_id, academic_year_id=component.academic_year_id,
            ).exists()
            if not assigned:
                raise PermissionDenied('You are not assigned to teach this subject in this section.')
        locked, reason, _ = MarkEntryLock.check_lock(
            school=enrollment.school, academic_year=component.academic_year, period=period,
            grade=enrollment.grade, subject=component.subject,
            teacher=user if R.role_of(user) == 'TEACHER' else None,
            section=enrollment.section, assessment_component=component,
        )
        if locked:
            raise PermissionDenied(reason or 'Mark entry is locked for this class.')

    def _audit(self, action, mark, before=None):
        from apps.audit.services import AuditService
        AuditService.log_action(
            school=mark.school, user=self.request.user, action=action,
            object_type='StudentMark', object_id=str(mark.pk), before_val=before or {},
            after_val={'mark_value': str(mark.mark_value), 'status': mark.status,
                       'enrollment': str(mark.enrollment_id), 'component': str(mark.assessment_component_id), 'via': 'api'},
            ip_address=AuditService.get_client_ip(self.request),
        )

    @staticmethod
    def _snapshot(mark):
        return {'mark_value': str(mark.mark_value), 'status': mark.status}

    def perform_create(self, serializer):
        data = serializer.validated_data
        self._check_write(data['enrollment'], data['assessment_component'], data.get('status'))
        super().perform_create(serializer)
        self._audit('MARK_API_CREATE', serializer.instance)

    def perform_update(self, serializer):
        instance = serializer.instance
        before = self._snapshot(instance)
        data = serializer.validated_data
        enrollment = data.get('enrollment', instance.enrollment)
        component = data.get('assessment_component', instance.assessment_component)
        self._check_write(enrollment, component, data.get('status'), instance)
        if (enrollment, component) != (instance.enrollment, instance.assessment_component):
            self._check_write(instance.enrollment, instance.assessment_component, None, instance)
        super().perform_update(serializer)
        self._audit('MARK_API_UPDATE', serializer.instance, before)

    def perform_destroy(self, instance):
        self._check_write(instance.enrollment, instance.assessment_component, None, instance)
        before = self._snapshot(instance)
        self._audit('MARK_API_DELETE', instance, before)
        super().perform_destroy(instance)


class StudentInvoiceViewSet(TenantScopedViewSet):
    read_roles = R.FINANCE | R.LEARNERS
    write_roles = R.FINANCE
    learner_lookup = 'student'
    queryset = StudentInvoice.objects.all().order_by('id')
    serializer_class = StudentInvoiceSerializer

    def _audit(self, action, invoice, before=None):
        from apps.audit.services import AuditService
        AuditService.log_action(
            school=invoice.school, user=self.request.user, action=action,
            object_type='StudentInvoice', object_id=str(invoice.pk), before_val=before or {},
            after_val={'total_amount': str(invoice.total_amount), 'due_date': str(invoice.due_date), 'via': 'api'},
            ip_address=AuditService.get_client_ip(self.request),
        )

    def perform_create(self, serializer):
        super().perform_create(serializer)
        self._audit('INVOICE_API_CREATE', serializer.instance)

    def perform_update(self, serializer):
        before = {'total_amount': str(serializer.instance.total_amount), 'due_date': str(serializer.instance.due_date)}
        super().perform_update(serializer)
        self._audit('INVOICE_API_UPDATE', serializer.instance, before)

    def perform_destroy(self, instance):
        self._audit('INVOICE_API_DELETE', instance, {'total_amount': str(instance.total_amount)})
        super().perform_destroy(instance)


@api_view(['POST'])
@permission_classes([AllowAny])
@extend_schema(
    summary="Authentication API Endpoint",
    request=ApiLoginRequestSerializer,
    responses={
        200: OpenApiResponse(description="Successful authentication with user profile and JWT tokens"),
        400: OpenApiResponse(description="Missing username or password"),
        401: OpenApiResponse(description="Invalid credentials"),
        403: OpenApiResponse(description="School account suspended"),
    }
)
def api_login_view(request):

    """
    Authentication API Endpoint for Seattle Academy & Ethiopian School SaaS.
    Accepts { "username": "...", "password": "..." }.
    Returns JSON auth status, user details, dashboard redirect path, and JWT tokens.
    """
    username = request.data.get('username')
    password = request.data.get('password')

    if not username or not password:
        return Response({'detail': 'Username and password are required.'}, status=status.HTTP_400_BAD_REQUEST)

    user = authenticate(request, username=username, password=password)
    if user is not None:
        if user.role != 'SUPER_ADMIN' and not user.is_superuser:
            if user.school and (user.school.status == 'SUSPENDED' or not user.school.is_active):
                return Response({'detail': 'School account is suspended.'}, status=status.HTTP_403_FORBIDDEN)

        gate = two_factor.api_gate(user, request.data.get('otp_code'))
        if gate:
            http_status, code, message = gate
            return Response({'detail': message, 'code': code}, status=http_status)

        login(request, user)
        refresh = RefreshToken.for_user(user)
        if two_factor.is_required_for(user):
            two_factor.mark_session_verified(request, user)
            refresh[two_factor.TOKEN_CLAIM] = True

        role_redirect_map = {
            'SUPER_ADMIN': '/super-admin/dashboard/',
            'SCHOOL_ADMIN': '/dashboard/',
            'PRINCIPAL': '/dashboard/',
            'REGISTRAR': '/dashboard/',
            'ACCOUNTANT': '/dashboard/',
            'LIBRARIAN': '/library/dashboard/',
            'TEACHER': '/teacher/',
            'PARENT': '/parent/',
            'STUDENT': '/student/',
        }
        redirect_url = role_redirect_map.get(user.role, '/dashboard/')
        if getattr(user, 'must_change_password', False):
            redirect_url = '/accounts/change-password/'

        return Response({
            'success': True,
            'user': {
                'id': user.id,
                'username': user.username,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'role': user.role,
                'school': user.school.name if user.school else None,
                'must_change_password': user.must_change_password,
            },
            'redirect_url': redirect_url,
            'tokens': {
                'refresh': str(refresh),
                'access': str(refresh.access_token),
            }
        }, status=status.HTTP_200_OK)

    return Response({'detail': 'Invalid credentials.'}, status=status.HTTP_401_UNAUTHORIZED)

api_login_view.cls.allow_password_change_pending = True
api_login_view.cls.serializer_class = ApiLoginRequestSerializer


@api_view(['POST'])
@throttle_classes([ScopedRateThrottle])
@permission_classes([permissions.IsAuthenticated])
@extend_schema(
    summary="Dedicated API Password Change Endpoint",
    request=ApiChangePasswordRequestSerializer,
    responses={
        200: OpenApiResponse(description="Password successfully changed"),
        400: OpenApiResponse(description="Validation error or mismatched passwords"),
    }
)
def api_change_password_view(request):

    """
    Dedicated API Password Change Endpoint.
    Allows authenticated users (including those with must_change_password=True)
    to safely update their credentials, clearing the must_change_password flag.
    Protected by auth_sensitive rate limiting (5 requests/minute).
    """
    current_password = request.data.get('current_password') or request.data.get('old_password')
    new_password = request.data.get('new_password') or request.data.get('new_password1')
    confirm_password = request.data.get('confirm_password') or request.data.get('new_password2')

    if not current_password or not new_password or not confirm_password:
        return Response({
            'detail': 'Current password, new password, and confirmation are required.',
            'code': 'MISSING_FIELDS'
        }, status=status.HTTP_400_BAD_REQUEST)

    if not request.user.check_password(current_password):
        return Response({
            'detail': 'Current password is incorrect.',
            'code': 'INVALID_CURRENT_PASSWORD'
        }, status=status.HTTP_400_BAD_REQUEST)

    if new_password != confirm_password:
        return Response({
            'detail': 'New password and confirmation do not match.',
            'code': 'PASSWORD_MISMATCH'
        }, status=status.HTTP_400_BAD_REQUEST)

    if current_password == new_password:
        return Response({
            'detail': 'New password cannot be the same as the current password.',
            'code': 'PASSWORD_IDENTICAL'
        }, status=status.HTTP_400_BAD_REQUEST)

    try:
        validate_password(new_password, user=request.user)
    except DjangoValidationError as exc:
        return Response({
            'detail': list(exc.messages),
            'code': 'PASSWORD_VALIDATION_FAILED'
        }, status=status.HTTP_400_BAD_REQUEST)

    # Set new password using standard PBKDF2 hasher and clear must_change_password flag
    request.user.set_password(new_password)
    request.user.must_change_password = False
    request.user.save(update_fields=['password', 'must_change_password'])

    # Preserve session if session-authenticated
    update_session_auth_hash(request, request.user)

    # Deliberately issue fresh tokens for the authenticated user
    refresh = RefreshToken.for_user(request.user)

    return Response({
        'success': True,
        'detail': 'Password changed successfully. You may now access all features.',
        'tokens': {
            'refresh': str(refresh),
            'access': str(refresh.access_token),
        }
    }, status=status.HTTP_200_OK)

api_change_password_view.cls.allow_password_change_pending = True
api_change_password_view.cls.throttle_scope = 'auth_sensitive'
api_change_password_view.cls.serializer_class = ApiChangePasswordRequestSerializer


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    otp_code = serializers.CharField(required=False, write_only=True, allow_blank=True,
                                     help_text='6-digit authenticator code (required for staff roles with two-factor login).')

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token['must_change_password'] = user.must_change_password
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        gate = two_factor.api_gate(self.user, attrs.get('otp_code'))
        if gate:
            http_status, code, message = gate
            body = {'detail': message, 'code': code}
            exc = AuthenticationFailed(body) if http_status == 401 else PermissionDenied(body)
            exc.status_code = http_status
            raise exc
        if two_factor.is_required_for(self.user):
            refresh = self.get_token(self.user)
            refresh[two_factor.TOKEN_CLAIM] = True
            data['refresh'] = str(refresh)
            data['access'] = str(refresh.access_token)
        data['must_change_password'] = self.user.must_change_password
        return data


class CustomTokenObtainPairView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer
    allow_password_change_pending = True


class CustomTokenRefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        refresh = self.token_class(attrs['refresh'])
        user_id = refresh.payload.get(jwt_settings.USER_ID_CLAIM, None)
        if user_id:
            user = User.objects.filter(**{jwt_settings.USER_ID_FIELD: user_id}).first()
            if user and getattr(jwt_settings, 'CHECK_REVOKE_TOKEN', False):
                current_hash = get_md5_hash_password(user.password)
                token_hash = refresh.payload.get(jwt_settings.REVOKE_TOKEN_CLAIM)
                if token_hash != current_hash:
                    raise AuthenticationFailed(
                        {
                            'detail': _("The user's password has been changed."),
                            'code': 'password_changed',
                        },
                        code="password_changed",
                    )

        data = super().validate(attrs)
        if user_id:
            try:
                user = User.objects.filter(id=user_id).first()
                if user:
                    data['must_change_password'] = user.must_change_password
            except Exception:
                logging.getLogger(__name__).warning('Suppressed error in validate()', exc_info=True)
        return data


class CustomTokenRefreshView(TokenRefreshView):
    serializer_class = CustomTokenRefreshSerializer
    allow_password_change_pending = True
