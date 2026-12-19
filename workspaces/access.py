"""Authorization and navigation for one account with independent roles in each lab."""

from collections import defaultdict

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Exists, OuterRef

from accounts.services import ROLES

from .models import Assignment, Laboratory

LAB_ROLES = ROLES - {"admin"}


def laboratory_users():
    """Staff choices can only name people assigned here after registration.

    This remains lazy for ModelChoiceFields declared when Django imports a form.
    The membership relation is resolved when a request evaluates the queryset.
    """
    user = get_user_model()
    roles = user.groups.through.objects.filter(user_id=OuterRef("pk"), group__name__in=ROLES)
    return user.objects.filter(Exists(roles) | ~Exists(Laboratory.objects.filter(primary=True)))


def review_users():
    """Account management reviews the full directory in the original lab."""
    from .schemas import active_lab

    if active_lab.get():
        return laboratory_users()
    return get_user_model().objects.all()


def assigned_roles(user):
    result = defaultdict(list)
    for code, role in (
        Assignment.objects.filter(user=user, group__name__in=LAB_ROLES)
        .order_by("lab__code", "group__name")
        .values_list("lab__code", "group__name")
    ):
        result[code].append(role)
    return dict(result)


def choices(user, *, managing=False):
    primary = sorted(user.groups.filter(name__in=ROLES).values_list("name", flat=True))
    assigned = assigned_roles(user)
    for lab in Laboratory.objects.filter(ready=True).select_related("site"):
        roles = primary if lab.primary else assigned.get(lab.code, [])
        if roles or managing:
            yield lab, roles


def replace_roles(actor, user, lab, roles):
    """Called under the account administration and target locks, before signing."""
    lab = (
        Laboratory.objects.select_for_update().filter(pk=lab.pk, primary=False, ready=True).first()
    )
    if lab is None or not roles.issubset(LAB_ROLES):
        raise ValidationError("Choose a ready laboratory and recognized laboratory roles.")
    if actor.pk == user.pk:
        raise PermissionDenied("Another administrator must assign your laboratories.")
    current = Assignment.objects.filter(user=user, lab=lab)
    current.exclude(group__name__in=roles).delete()
    for name in sorted(roles):
        group = Group.objects.get_or_create(name=name)[0]
        Assignment.objects.get_or_create(user=user, lab=lab, group=group)
    return lab
