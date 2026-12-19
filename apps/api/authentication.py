from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication

from apps.accounts import two_factor


class TwoFactorJWTAuthentication(JWTAuthentication):
    """
    JWT authentication that refuses tokens issued without a two-factor check
    for roles that require it (including tokens issued before 2FA existed).
    """

    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            return None
        user, token = result
        if two_factor.is_required_for(user) and not token.get(two_factor.TOKEN_CLAIM):
            raise AuthenticationFailed(
                'This token was issued without two-factor verification. Sign in again with your authenticator code.',
                code='TWO_FACTOR_REQUIRED',
            )
        return user, token


try:  # Keep "Bearer <JWT>" in the OpenAPI docs for the 2FA-aware authenticator.
    from drf_spectacular.contrib.rest_framework_simplejwt import SimpleJWTScheme

    class TwoFactorJWTScheme(SimpleJWTScheme):
        target_class = 'apps.api.authentication.TwoFactorJWTAuthentication'
        name = 'jwtAuth'
except ImportError:  # pragma: no cover
    pass
