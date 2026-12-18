from rest_framework.permissions import BasePermission
from rest_framework.exceptions import PermissionDenied


class PasswordChangeRequiredException(PermissionDenied):
    status_code = 403
    default_detail = "Password change required before accessing API."
    default_code = "PASSWORD_CHANGE_REQUIRED"


class IsPasswordChangeCompleted(BasePermission):
    """
    Blocks authenticated users with `must_change_password=True` from accessing
    protected API business endpoints.
    """
    message = "Password change required before accessing API."
    code = "PASSWORD_CHANGE_REQUIRED"

    def has_permission(self, request, view):
        user = getattr(request, 'user', None)
        if user and user.is_authenticated and getattr(user, 'must_change_password', False):
            # Check if view is exempt (e.g. password change endpoint)
            if (
                getattr(view, 'allow_password_change_pending', False) or
                getattr(getattr(view, 'cls', None), 'allow_password_change_pending', False)
            ):
                return True

            raise PermissionDenied(
                detail={
                    'detail': self.message,
                    'code': self.code
                },
                code=self.code
            )
        return True


class RoleScopedAccess(BasePermission):
    """Role gate for TenantScopedViewSet: read_roles for safe methods, write_roles otherwise.

    Students and parents can never write through the API.
    """
    message = "You do not have permission to perform this action."

    def has_permission(self, request, view):
        from rest_framework.permissions import SAFE_METHODS
        from core.permissions.roles import has_role, LEARNERS, role_of

        if request.method in SAFE_METHODS:
            return has_role(request.user, getattr(view, 'read_roles', frozenset()))
        if role_of(request.user) in LEARNERS:
            return False
        return has_role(request.user, getattr(view, 'write_roles', frozenset()))
