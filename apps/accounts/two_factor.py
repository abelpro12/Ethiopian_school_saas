"""
Two-factor authentication (TOTP) for staff accounts.

- Roles in settings.TWO_FACTOR_REQUIRED_ROLES must enroll and verify a code
  after every password login (web session) and to obtain API tokens.
- Codes: 6-digit TOTP (RFC 6238), +/- one 30s step of clock drift, each time
  step accepted at most once (replay protection).
- Backup codes: 10 single-use codes, stored hashed.
"""
import base64
import io
import secrets

import pyotp
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.utils import timezone

from .models import TwoFactorBackupCode, TwoFactorDevice

ISSUER = 'EthioSchool'
SESSION_KEY = '2fa_verified_user'
BACKUP_CODE_COUNT = 10

DEFAULT_REQUIRED_ROLES = ('SUPER_ADMIN', 'SCHOOL_ADMIN', 'PRINCIPAL', 'ACCOUNTANT', 'HR_MANAGER')


def enforcement_enabled():
    return getattr(settings, 'TWO_FACTOR_ENFORCED', True)


def required_roles():
    return tuple(getattr(settings, 'TWO_FACTOR_REQUIRED_ROLES', DEFAULT_REQUIRED_ROLES))


def is_required_for(user):
    if not enforcement_enabled() or not user or not user.is_authenticated:
        return False
    role = 'SUPER_ADMIN' if user.is_superuser else getattr(user, 'role', None)
    return role in required_roles()


def active_device(user):
    return TwoFactorDevice.objects.filter(user=user, confirmed=True).first()


def is_enabled(user):
    return active_device(user) is not None


# --- enrollment ----------------------------------------------------------------
def start_enrollment(user):
    """Create (or reuse) a pending device and return it. Never replaces a confirmed one."""
    device, created = TwoFactorDevice.objects.get_or_create(user=user, defaults={'secret': pyotp.random_base32()})
    if not created and not device.confirmed and not device.secret:
        device.secret = pyotp.random_base32()
        device.save(update_fields=['secret'])
    return device


def provisioning_uri(user, device):
    return pyotp.TOTP(device.secret).provisioning_uri(name=user.username, issuer_name=ISSUER)


def qr_code_data_uri(text):
    import qrcode
    img = qrcode.make(text, box_size=6, border=2)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()


def _accept_totp(device, code):
    """Verify a TOTP code with +/-1 step drift and replay protection. Returns True if accepted."""
    code = (code or '').strip().replace(' ', '')
    if not (code.isdigit() and len(code) == 6):
        return False
    totp = pyotp.TOTP(device.secret)
    now_step = int(timezone.now().timestamp()) // totp.interval
    for step in (now_step - 1, now_step, now_step + 1):
        if step <= device.last_used_step:
            continue
        if secrets.compare_digest(totp.generate_otp(step), code):
            updated = TwoFactorDevice.objects.filter(pk=device.pk, last_used_step__lt=step).update(last_used_step=step)
            if updated:
                device.last_used_step = step
                return True
    return False


def confirm_enrollment(user, code):
    """Confirm the pending device with a first code. Returns backup codes on success, else None."""
    device = TwoFactorDevice.objects.filter(user=user, confirmed=False).first()
    if device is None or not _accept_totp(device, code):
        return None
    device.confirmed = True
    device.confirmed_at = timezone.now()
    device.save(update_fields=['confirmed', 'confirmed_at'])
    return regenerate_backup_codes(user)


# --- verification ----------------------------------------------------------------
def verify(user, code):
    """Accept a TOTP code or an unused backup code. Returns 'totp', 'backup' or None."""
    device = active_device(user)
    if device is None:
        return None
    if _accept_totp(device, code):
        return 'totp'
    normalized = (code or '').strip().replace(' ', '').replace('-', '').lower()
    if len(normalized) != 10:
        return None
    with transaction.atomic():
        for backup in TwoFactorBackupCode.objects.select_for_update().filter(user=user, used_at__isnull=True):
            if check_password(normalized, backup.code_hash):
                backup.used_at = timezone.now()
                backup.save(update_fields=['used_at'])
                return 'backup'
    return None


def regenerate_backup_codes(user):
    """Replace all backup codes; returns the new plain codes (shown once)."""
    plain = [secrets.token_hex(5) for _ in range(BACKUP_CODE_COUNT)]  # 10 hex chars
    with transaction.atomic():
        TwoFactorBackupCode.objects.filter(user=user).delete()
        TwoFactorBackupCode.objects.bulk_create(
            [TwoFactorBackupCode(user=user, code_hash=make_password(c)) for c in plain]
        )
    return [f'{c[:5]}-{c[5:]}' for c in plain]


def remaining_backup_codes(user):
    return TwoFactorBackupCode.objects.filter(user=user, used_at__isnull=True).count()


def reset(user):
    """Remove a user's device and backup codes (they re-enroll at next login)."""
    TwoFactorDevice.objects.filter(user=user).delete()
    TwoFactorBackupCode.objects.filter(user=user).delete()


# --- session ----------------------------------------------------------------------
def mark_session_verified(request, user):
    request.session[SESSION_KEY] = str(user.pk)


def session_is_verified(request, user):
    return request.session.get(SESSION_KEY) == str(user.pk)


def rate_limited(user):
    """True after 10 failed-or-attempted codes per 15 minutes for this user."""
    from django.core.cache import cache
    from apps.accounts.views import atomic_rate_limit_increment
    try:
        return atomic_rate_limit_increment(cache, f"ratelimit:2fa:{user.pk}", timeout=900) > 10
    except Exception:
        return False


# --- API (JWT) --------------------------------------------------------------------
TOKEN_CLAIM = 'tfa'


def api_gate(user, code):
    """
    Check 2FA for a token request. Returns None if tokens may be issued, else
    (http_status, error_code, message). Required roles must have enrolled on the
    web and must send a current code as `otp_code`.
    """
    if not is_required_for(user):
        return None
    if not is_enabled(user):
        return (403, 'TWO_FACTOR_SETUP_REQUIRED',
                'Two-factor login is required for your role. Sign in on the website once to set it up.')
    if not code:
        return (401, 'TWO_FACTOR_REQUIRED', 'Send the 6-digit code from your authenticator app as otp_code.')
    if rate_limited(user):
        return (429, 'TWO_FACTOR_RATE_LIMITED', 'Too many attempts. Try again in 15 minutes.')
    if not verify(user, code):
        return (401, 'TWO_FACTOR_INVALID', 'Invalid two-factor code.')
    return None
