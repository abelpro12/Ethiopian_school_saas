"""
Force Password Change Middleware for EthioSchool SaaS.

When a user's `must_change_password` flag is True, they are redirected to
the password change page after every request until they update their password.

Security rationale:
  - Prevents students/parents from logging in with default auto-generated
    temporary passwords permanently.
  - Applies to ALL authenticated users; admins who create accounts must also
    change their own passwords if flagged.
  - Does NOT apply to:
    - Unauthenticated requests (handled by @login_required elsewhere).
    - The password change URL itself (would cause infinite redirect loop).
    - The logout URL (user must be able to log out).
    - The Django admin (admins manage their own passwords there).
    - Static / media files.
    - API endpoints (JWT-authenticated endpoints should handle this separately).
"""

import logging
from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse
from django.http import JsonResponse


# URLs that are always allowed regardless of must_change_password status.
EXEMPT_URL_PREFIXES = (
    '/accounts/change-password/',
    '/accounts/logout/',
    '/logout/',
    '/admin/login/',
    '/admin/logout/',
    '/api/v1/auth/login/',
    '/api/v1/auth/change-password/',
    '/api/v1/token/',
    '/api/v1/schema/',
    '/api/v1/docs/',
    '/api/v1/swagger/',
    '/api/v1/redoc/',
    '/static/',
    '/media/',
    '/__debug__/',
)


class ForcePasswordChangeMiddleware:
    """
    Redirects authenticated users with `must_change_password=True` to the
    For non-exempt API endpoints, returns a 403 Forbidden with PASSWORD_CHANGE_REQUIRED.
    password change page before they can access any other page.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            request.user.is_authenticated
            and getattr(request.user, 'must_change_password', False)
            and not any(request.path.startswith(prefix) for prefix in EXEMPT_URL_PREFIXES)
        ):
            if request.path.startswith('/api/'):
                return JsonResponse({
                    'detail': 'Password change required before accessing API.',
                    'code': 'PASSWORD_CHANGE_REQUIRED'
                }, status=403)
            return redirect('/accounts/change-password/')

        return self.get_response(request)


class UserPresenceMiddleware:
    """
    Tracks user active presence in EthioSchool SaaS.
    Throttles database writes to once every 2 minutes per user.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if hasattr(request, 'user') and request.user.is_authenticated:
            try:
                from django.utils import timezone
                now = timezone.now()
                last = getattr(request.user, 'last_seen', None)
                if not last or (now - last).total_seconds() > 120:
                    request.user.last_seen = now
                    request.user.save(update_fields=['last_seen'])
            except Exception:
                logging.getLogger(__name__).warning('Suppressed error in __call__()', exc_info=True)

        return self.get_response(request)


TWO_FACTOR_EXEMPT_PREFIXES = (
    '/accounts/2fa/',
    '/accounts/change-password/',
    '/logout/',
    '/accounts/logout/',
    '/login/',
    '/static/',
    '/media/',
    '/health/',
    '/ready/',
    '/i18n/',
    '/csp-report/',
    '/admin/logout/',
    # Token endpoints enforce the code themselves
    '/api/v1/auth/login/',
    '/api/v1/token/',
)


class TwoFactorMiddleware:
    """
    After a password login, staff in TWO_FACTOR_REQUIRED_ROLES must verify a
    TOTP (or backup) code before using the session; users who have not set
    up an authenticator are sent to enrollment first.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from apps.accounts import two_factor

        user = getattr(request, 'user', None)
        if (
            user is not None
            and user.is_authenticated
            and two_factor.is_required_for(user)
            and not two_factor.session_is_verified(request, user)
            and not any(request.path.startswith(p) for p in TWO_FACTOR_EXEMPT_PREFIXES)
        ):
            if request.path.startswith('/api/'):
                return JsonResponse({
                    'detail': 'Two-factor verification required.',
                    'code': 'TWO_FACTOR_REQUIRED',
                }, status=403)
            target = 'two_factor_verify' if two_factor.is_enabled(user) else 'two_factor_setup'
            from urllib.parse import urlencode
            nxt = request.get_full_path()
            return redirect(f"{reverse(target)}?{urlencode({'next': nxt})}")

        return self.get_response(request)


class UserLanguageMiddleware:
    """Activate a signed-in user's saved interface language (overrides cookie/browser)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.utils import translation

        user = getattr(request, 'user', None)
        lang = getattr(user, 'language', '') if user is not None and user.is_authenticated else ''
        if lang and lang in dict(settings.LANGUAGES):
            translation.activate(lang)
            request.LANGUAGE_CODE = lang
        return self.get_response(request)
