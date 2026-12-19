"""Account attention filters shared by Users and roles and the Admin dashboard."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef, Q
from django_otp.plugins.otp_totp.models import TOTPDevice

from core.models import PINCredential

from . import two_factor
from .inactivity import current_threshold
from .models import LoginThrottle, SecurityKey
from .services import ROLES

ATTENTION = (
    ("locked", "Locked"),
    ("factor_stopped", "Two-factor sign-in stopped"),
    ("password", "Password change required"),
    ("pin", "No signature PIN"),
    ("unused", "Unused"),
)
TWO_FACTOR = (("on", "On"), ("off", "Off"), ("required", "Required but off"))
_HAS_FACTOR = Q(has_app=True) | Q(has_key=True)


def _pins():
    return PINCredential.objects.filter(user_id=OuterRef("pk"))


def _throttles():
    return LoginThrottle.objects.filter(user_id=OuterRef("pk"))


def account_states(now):
    return get_user_model().objects.annotate(
        has_app=Exists(TOTPDevice.objects.filter(user_id=OuterRef("pk"), confirmed=True)),
        has_key=Exists(SecurityKey.objects.filter(user_id=OuterRef("pk"))),
        sign_in_locked=Exists(_throttles().filter(locked_until__gt=now)),
        pin_locked=Exists(_pins().filter(locked_until__gt=now)),
        factor_stopped=_HAS_FACTOR
        & Exists(_throttles().filter(code_failures__gte=two_factor.CODE_FAILURE_LIMIT)),
    )


def with_two_factor(users, choice):
    if choice == "on":
        return users.filter(_HAS_FACTOR)
    if choice == "off":
        return users.filter(has_app=False, has_key=False)
    if choice == "required":
        return two_factor.required_accounts(users).filter(
            is_active=True, has_app=False, has_key=False
        )
    return users


def needing_attention(users, choice, now, *, days=None):
    if not choice:
        return users
    users = users.filter(is_active=True)
    if choice == "locked":
        return users.filter(Q(sign_in_locked=True) | Q(pin_locked=True))
    if choice == "factor_stopped":
        return users.filter(factor_stopped=True)
    if choice == "password":
        return users.filter(password_change_required=True)

    members = get_user_model().groups.through.objects.filter(
        user_id=OuterRef("pk"), group__name__in=ROLES
    )
    from workspaces.models import Assignment

    users = users.filter(
        Exists(members) | Exists(Assignment.objects.filter(user_id=OuterRef("pk")))
    )
    if choice == "pin":
        return users.filter(~Exists(_pins()))

    unused = Q(last_login__isnull=True)
    if days is not None:
        unused |= Q(last_login__lt=now - timedelta(days=days))
    return users.filter(unused)


def filter_attention(users, choice, now):
    days = current_threshold().days if choice == "unused" else None
    return needing_attention(users, choice, now, days=days)
