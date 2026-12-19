"""The sidebar: its sections, items, who sees them and which item a page marks current.

This is the one declaration of the route-to-item mapping (docs/ui-standards.md, "One destination
has one navigation home"). An item marks the page current when the page's URL namespace is one of
its namespaces, or its view name is one of its views. A route belongs to one item at most; account
pages other than the listed ones mark none. Visibility follows the flags of
accounts.context_processors.account_navigation; views still enforce every permission.
"""

from dataclasses import dataclass

from django.urls import reverse
from django.utils.functional import Promise
from django.utils.translation import pgettext_lazy


@dataclass(frozen=True)
class NavItem:
    label: str | Promise
    url_name: str
    icon: str
    namespaces: tuple[str, ...] = ()  # every page of these URL namespaces marks the item
    views: tuple[str, ...] = ()  # further view names ("core:rules") that mark it
    except_views: tuple[str, ...] = ()  # pages of its namespaces that belong to another item
    requires: str = ""  # context flag that must be true to show the item


@dataclass(frozen=True)
class NavSection:
    key: str
    label: str | Promise
    items: tuple[NavItem, ...]
    requires: str = ""  # context flag that must be true to show the section


# The home page and its tabs (quality/role_dashboards.py).
HOME_VIEWS = (
    "quality:dashboard",
    "quality:flow",
    "quality:quality_dashboard",
    "quality:reviewer_dashboard",
    "quality:analyst_dashboard",
    "quality:auditor_dashboard",
    "quality:admin_dashboard",
)

SECTIONS = (
    NavSection(
        "work",
        pgettext_lazy("Sidebar section", "Work"),
        (
            NavItem(
                pgettext_lazy("Sidebar item", "Dashboard"),
                "quality:dashboard",
                "house",
                views=HOME_VIEWS,
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Lots"),
                "quality:lot_list",
                "box-seam",
                ("quality", "manufacturing"),
                except_views=HOME_VIEWS,
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Sampling"),
                "sampling:lots",
                "eyedropper",
                ("sampling",),
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Testing"),
                "analytical:test_list",
                "clipboard2-data",
                ("analytical",),
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Worksheets"),
                "worksheets:list",
                "journal-text",
                ("worksheets",),
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Planning"),
                "planning:work_list",
                "calendar3",
                ("planning",),
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Stability"),
                "stability:overview",
                "thermometer-half",
                ("stability",),
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Trends"),
                "trending:chart_list",
                "graph-up",
                ("trending",),
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Monitoring"),
                "monitoring:point_list",
                "droplet",
                ("monitoring",),
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Cleaning"),
                "cleaning:plan_list",
                "stars",
                ("cleaning",),
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Laboratory"),
                "laboratory:overview",
                "tools",
                ("laboratory",),
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Scan"), "labels:scan", "qr-code-scan", ("labels",)
            ),
        ),
        requires="can_view_workspace",
    ),
    NavSection(
        "configuration",
        pgettext_lazy("Sidebar section", "Configuration"),
        (
            NavItem(
                pgettext_lazy("Sidebar item", "Specifications"),
                "catalog:specifications",
                "file-earmark-ruled",
                ("catalog",),
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Suppliers"),
                "suppliers:list",
                "truck",
                ("suppliers",),
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Rule sets"),
                "core:rules",
                "list-check",
                views=("core:rules", "core:rule_approve"),
            ),
        ),
        requires="can_view_workspace",
    ),
    NavSection(
        "records",
        pgettext_lazy("Sidebar section", "Records"),
        (
            NavItem(
                pgettext_lazy("Sidebar item", "Certificates"),
                "reporting:list",
                "file-earmark-check",
                ("reporting",),
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Impact assessments"),
                "impact:list",
                "exclamation-octagon",
                ("impact",),
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Validation"),
                "validation:use_list",
                "ui-checks",
                ("validation",),
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Audit trail"),
                "core:audit",
                "clock-history",
                views=("core:audit",),
                requires="can_view_audit",
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Assistant calls"),
                "assistants:calls",
                "list",
                views=("assistants:calls",),
                requires="can_view_assistant_calls",
            ),
        ),
        requires="can_view_workspace",
    ),
    NavSection(
        "account",
        pgettext_lazy("Sidebar section", "Account"),
        (
            NavItem(
                pgettext_lazy("Sidebar item", "Signature PIN"),
                "core:pin_status",
                "key",
                views=("core:pin_status", "core:pin"),
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Account access"),
                "accounts:access",
                "person-circle",
                views=(
                    "accounts:access",
                    "accounts:password",
                    "accounts:password_change",
                    "accounts:two_factor",
                    "accounts:two_factor_setup",
                    "accounts:security_key_add",
                    "accounts:single_sign_on",
                ),
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Users and roles"),
                "accounts:user_list",
                "people",
                views=(
                    "accounts:user_list",
                    "accounts:user_create",
                    "accounts:user_detail",
                    "accounts:user_action",
                    "accounts:inactivity_threshold",
                    "accounts:inactivity_threshold_change",
                ),
                requires="can_manage_accounts",
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Assistant access"),
                "assistants:access",
                "gear",
                views=("assistants:access", "assistants:access_change"),
                requires="can_manage_accounts",
            ),
            NavItem(
                pgettext_lazy("Sidebar item", "Sign-in announcement"),
                "accounts:announcement",
                "megaphone",
                views=("accounts:announcement", "accounts:announcement_change"),
                requires="can_manage_accounts",
            ),
        ),
        requires="is_authenticated",
    ),
)


def _flag(flags, name):
    return not name or bool(flags.get(name))


def nav_sections(request, flags):
    """The visible sections, each {key, label, items: [{label, url, icon, current}]}.

    flags: the account_navigation values plus is_authenticated. Empty sections are left out.
    """
    match = getattr(request, "resolver_match", None)
    namespace = match.namespace if match else ""
    view_name = match.view_name if match else ""
    sections = []
    for section in SECTIONS:
        if not _flag(flags, section.requires):
            continue
        items = [
            {
                "label": item.label,
                "url": reverse(item.url_name),
                "icon": item.icon,
                "current": view_name not in item.except_views
                and (namespace in item.namespaces or view_name in item.views),
            }
            for item in section.items
            if _flag(flags, item.requires)
        ]
        if items:
            sections.append({"key": section.key, "label": section.label, "items": items})
    return sections
