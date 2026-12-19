from django.utils.translation import pgettext_lazy

from core.services import AUDIT_READ_ROLES
from workspaces.schemas import current_laboratory

from .services import ROLES

ROLE_LABELS = {
    "admin": pgettext_lazy("Staff role", "Admin"),
    "analyst": pgettext_lazy("Staff role", "Analyst"),
    "auditor": pgettext_lazy("Staff role", "Auditor"),
    "quality": pgettext_lazy("Staff role", "Quality"),
    "reviewer": pgettext_lazy("Staff role", "Reviewer"),
}


def account_navigation(request):
    roles = set()
    if request.user.is_authenticated and request.user.is_active:
        roles = set(request.user.groups.filter(name__in=ROLES).values_list("name", flat=True))
    return {
        "current_lab": current_laboratory() if roles else None,
        "can_view_workspace": bool(roles),
        "can_view_audit": bool(roles & AUDIT_READ_ROLES),
        "can_manage_accounts": "admin" in roles,
        # The signed-in account's laboratory roles as the account pages name them (top bar).
        "role_names": ", ".join(str(ROLE_LABELS[role]) for role in sorted(roles)),
        # The roles themselves, for the pages served only to one role (What's new links).
        "account_roles": frozenset(roles),
    }
