"""The administrator's signed inactivity threshold."""

from django.core.exceptions import ValidationError
from django.views.decorators.debug import sensitive_variables

from core.services import require_role, sign_transition

from .administration import reason_required
from .models import InactivityThreshold

MEANING = "inactivity_threshold_changed"
MAX_DAYS = 32767


def current_threshold():
    return InactivityThreshold.objects.filter(pk=1).first() or InactivityThreshold(pk=1)


@sensitive_variables("pin")
def change_threshold(*, actor, pin, expected_revision, days, reason):
    require_role(actor, "admin")
    reason_required(reason)
    if days is not None and (type(days) is not int or not 1 <= days <= MAX_DAYS):
        raise ValidationError(f"Enter a whole number from 1 to {MAX_DAYS} days.")

    def prepare():
        InactivityThreshold.objects.get_or_create(pk=1)

    def apply(locked):
        if locked.days == days:
            raise ValidationError("The inactivity threshold already has this value.")
        locked.days = days

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=InactivityThreshold(pk=1),
        expected_revision=expected_revision,
        meaning=MEANING,
        reason=reason,
        permission="admin",
        apply=apply,
        prepare=prepare,
    )
