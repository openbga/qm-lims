"""The home page's frame: a tab for each role dashboard the person holds, then QC flow.

A role dashboard is a list of sections in a fixed order (work, then risk, then figures), at most
MAX_SECTIONS. Each section declares the roles that see it and the modules (Django apps) it
belongs to; a section of a module the deployment does not install is left out. Each queue of a
section counts through the function its linked list filters with (one aggregate query over the
list's queryset, or the list's own rows where the list is built in Python), so its count is the
rows the list shows when it is opened. Figures are calculated on request and nothing is stored
but the tab last chosen (the ``home.tab`` preference). A section that fails to calculate says so
in its place; the others still show.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime

from django.apps import apps
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from core import preferences

logger = logging.getLogger(__name__)

ROLE_ORDER = ("quality", "reviewer", "analyst", "auditor", "admin")  # the default tab's order
FLOW = "flow"
PREFERENCE = "home.tab"
TAB_KEYS = (*ROLE_ORDER, FLOW)
KIND_ORDER = ("work", "risk", "figures")
MAX_SECTIONS = 7


@dataclass(frozen=True)
class Dashboard:
    role: str
    label: str  # the tab's words
    url_name: str


# The role dashboards built so far, by role.
DASHBOARDS = {
    "quality": Dashboard("quality", "Quality", "quality:quality_dashboard"),
    "reviewer": Dashboard("reviewer", "Reviewer", "quality:reviewer_dashboard"),
    "analyst": Dashboard("analyst", "Analyst", "quality:analyst_dashboard"),
    "auditor": Dashboard("auditor", "Auditor", "quality:auditor_dashboard"),
    "admin": Dashboard("admin", "Admin", "quality:admin_dashboard"),
}


def held_roles(user):
    return set(user.groups.values_list("name", flat=True)) if user.is_active else set()


def offered(user, held=None):
    """The role dashboards ``user`` holds the role of, in ROLE_ORDER."""
    held = held_roles(user) if held is None else held
    return [DASHBOARDS[role] for role in ROLE_ORDER if role in DASHBOARDS and role in held]


def choices(user, held=None):
    """{tab key: address} of the tabs offered to ``user``: each role dashboard held, then QC
    flow."""
    found = {d.role: reverse(d.url_name) for d in offered(user, held)}
    found[FLOW] = reverse("quality:flow")
    return found


def tabs(user, current, held=None):
    """The home page's tabs: each role dashboard held, then QC flow. A single tab is no choice,
    so a person holding no role dashboard gets none. Each tab goes through the home page, which
    keeps it as the tab chosen."""
    labels = {d.role: d.label for d in offered(user, held)}
    if not labels:
        return []
    labels[FLOW] = "QC flow"
    home = reverse("quality:dashboard")
    return [
        {"label": label, "url": f"{home}?tab={key}", "current": key == current}
        for key, label in labels.items()
    ]


def home_url(request):
    """The tab the home page opens: the one last chosen while it is still offered, else the
    first role dashboard held, else QC flow."""
    found = choices(request.user)
    saved = preferences.for_request(request).get(PREFERENCE)
    if saved in found:
        return found[saved]
    return next(iter(found.values()))


def choose(request, key):
    """The address of tab ``key`` when it is offered, kept as the tab chosen; None otherwise.

    Only a choice between two or more tabs is kept, so that a person offered one tab keeps the
    default as later dashboards arrive; and a shared demonstration account keeps none, so that
    every visitor starts from the same tab. Presentation only: when it cannot be kept (the
    account holds too many saved preferences, or another request saved it at the same moment)
    the tab still opens."""
    found = choices(request.user)
    if key not in found:
        return None
    if len(found) > 1 and not request.user.credentials_locked:
        try:
            preferences.save(request, PREFERENCE, key)
        except ValueError, IntegrityError:
            logger.warning("The home tab of user %s was not kept", request.user.pk)
    return found[key]


# --- Sections ----------------------------------------------------------------------------------


@dataclass
class Queue:
    """One queue row (quality/includes/queue.html). ``parts`` are (text, tone) status labels of
    the part of the count that needs attention first ("2 overdue"); ``empty`` says plainly that
    nothing waits."""

    label: str
    count: int
    oldest: object = None  # a date or datetime, or None
    tone: str = "neutral"
    status: str = ""
    url: str = ""
    parts: tuple = ()
    oldest_label: str = "Oldest"
    oldest_format: str = "Y-m-d"  # a date filter format: "Y-m-d H:i T" for a moment
    empty: str = ""

    @property
    def oldest_day(self):
        """QC flow shows a calendar day even when the source is a recorded instant."""
        if isinstance(self.oldest, datetime):
            return timezone.localdate(self.oldest)
        return self.oldest


@dataclass
class Item:
    """One row of a section's short list (the five soonest holding times, the five oldest items
    waiting)."""

    label: str
    url: str
    when: object  # date, datetime or None when unset
    status: str
    tone: str
    dated: bool = False  # only the day of ``when`` is known: shown without a time


@dataclass
class Body:
    queues: list
    items: list = field(default_factory=list)
    items_title: str = ""
    items_when: str = "Start by"  # the heading of the items' time column
    note: str = ""  # a muted line under the queues ("No attention threshold ... is set")


@dataclass(frozen=True)
class Section:
    key: str
    title: str
    kind: str  # one of KIND_ORDER
    roles: tuple  # who sees it
    modules: tuple  # the Django apps it belongs to: all installed, or it is left out
    build: object  # (user, today, now) -> Body


@dataclass
class Shown:
    section: Section
    at: object  # when its figures were calculated
    body: Body | None  # None when it failed

    @property
    def failed(self):
        return self.body is None

    @property
    def section_id(self):
        return f"section-{self.section.key}"

    @property
    def heading_id(self):
        return f"section-{self.section.key}-heading"


def visible(sections, held):
    """The sections ``held`` roles see whose module is installed, work first, then risk, then
    figures."""
    found = [
        s
        for s in sections
        if set(s.roles) & held and all(apps.is_installed(module) for module in s.modules)
    ]
    return sorted(found, key=lambda s: KIND_ORDER.index(s.kind))[:MAX_SECTIONS]


def calculate(sections, user, held=None):
    """Each visible section with its figures, calculated now. A section that fails is logged and
    shown as failed; its queries roll back alone, so the others still show."""
    held = held_roles(user) if held is None else held
    today = timezone.localdate()
    shown = []
    for section in visible(sections, held):
        now = timezone.now()
        try:
            with transaction.atomic():
                body = section.build(user, today, now)
        except Exception:
            logger.exception("Dashboard section %s could not be calculated", section.key)
            body = None
        shown.append(Shown(section, now, body))
    return shown
