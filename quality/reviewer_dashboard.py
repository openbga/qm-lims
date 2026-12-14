"""The reviewer's dashboard: what do I review next, what will miss its due date while it waits
for review, and what is waiting that I may not sign myself.

Every queue counts through the function its linked list filters with (the Awaiting my review,
acceptance or release choice of each list), which leaves out what this person may not sign by
the rule of the signing itself: a record whose data they recorded and, where a method version
asks for qualified reviewers, a test without their current qualification to review that method.
A record nobody may sign yet still counts and ages. Each such
function annotates its rows with ``waiting_since``, from which the oldest age, the part waiting
longer than the laboratory's attention threshold for review (planning.Threshold) and the five
oldest items come. The counts equal their lists (planning/tests/test_reviewer_dashboard.py). No
figures: a reviewer opens Figures for them.
"""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from urllib.parse import urlencode

from django.apps import apps
from django.db.models import Count, Min, Q
from django.urls import reverse
from django.utils import timezone

from core.display import display_number

from .role_dashboards import Body, Item, Queue, Section

REVIEWER = ("reviewer",)
OLDEST = 5  # items listed in Waiting too long


def link(url_name, **params):
    return f"{reverse(url_name)}?{urlencode(params)}"


def _days(n):
    return f"{display_number(n)} day{'' if n == 1 else 's'}"


@dataclass(frozen=True)
class Source:
    """One queue of records awaiting this person's signature: the list it opens and how its rows
    are named in Waiting too long."""

    key: str
    label: str
    module: str  # the Django app whose list it is
    rows: object  # (user) -> the list's queryset, annotated with waiting_since
    url: str  # the list, filtered to the queue
    item: object  # (record) -> (label, address)
    related: tuple = ()  # select_related for the item labels; none joins nothing (oldest_rows)
    oldest_label: str = "Oldest"
    dated: bool = False  # waiting_since is a date, not a moment
    empty: str = ""


def _tests(user):
    from analytical.views import reviewable_by

    return reviewable_by(user)


def _monitoring_samples(user):
    from monitoring.views import samples_to_review

    return samples_to_review(user)


def _test_isolates(user):
    from analytical.isolate_views import isolates_to_review

    return isolates_to_review(user)


def _monitoring_isolates(user):
    from monitoring.isolate_views import isolates_to_review

    return isolates_to_review(user)


def _pulls(user):
    from stability.views import pulls_to_accept

    return pulls_to_accept(user)


def _supplier_results(user):
    from quality.reliance import lots_with_results_to_accept

    return lots_with_results_to_accept(user)


def _calibrations(user):
    from laboratory.views import calibrations_to_accept

    return calibrations_to_accept(user)


def _reagents(user):
    from laboratory.views import reagents_to_release

    return reagents_to_release(user)


def _detail(url_name, attribute="pk"):
    def item(record):
        return str(record), reverse(url_name, args=[getattr(record, attribute)])

    return item


def _test_item(test):
    return f"{test.label} · {test.test_code}", reverse("analytical:test_detail", args=[test.pk])


def _calibration_item(calibration):
    return (
        f"{calibration.equipment.asset_id} calibration",
        reverse("laboratory:equipment_detail", args=[calibration.equipment_id]),
    )


SOURCES = {
    s.key: s
    for s in (
        Source(
            "tests",
            "Tests awaiting my review",
            "analytical",
            _tests,
            link("analytical:test_list", state="to_review"),
            _test_item,
            (),
            "Oldest submission",
            empty="No test awaits your review.",
        ),
        Source(
            "monitoring",
            "Monitoring samples awaiting my review",
            "monitoring",
            _monitoring_samples,
            link("monitoring:sample_list", status="mine"),
            _detail("monitoring:sample_detail"),
            ("point",),
            "Oldest readings",
            empty="No monitoring sample awaits your review.",
        ),
        Source(
            "test-isolates",
            "Identifications of test isolates awaiting my review",
            "analytical",
            _test_isolates,
            link("analytical:isolate_list", status="mine"),
            _detail("analytical:isolate_detail"),
            empty="No identification of a test isolate awaits your review.",
        ),
        Source(
            "monitoring-isolates",
            "Identifications of monitoring isolates awaiting my review",
            "monitoring",
            _monitoring_isolates,
            link("monitoring:isolate_list", status="mine"),
            _detail("monitoring:isolate_detail"),
            empty="No identification of a monitoring isolate awaits your review.",
        ),
        Source(
            "pulls",
            "Pulls awaiting my acceptance",
            "stability",
            _pulls,
            link("stability:pull_list", status="mine"),
            _detail("stability:pull_detail"),
            ("study", "timepoint__condition"),
            "Oldest pulled",
            dated=True,
            empty="No stability pull awaits your acceptance.",
        ),
        Source(
            "supplier",
            "Lots with supplier results awaiting my acceptance",
            "quality",
            _supplier_results,
            link("quality:lot_list", queue="supplier-results-mine"),
            lambda lot: (lot.number, reverse("quality:lot_detail", args=[lot.pk])),
            oldest_label="Oldest proposal",
            empty="No supplier result awaits your acceptance.",
        ),
        Source(
            "calibrations",
            "Calibrations awaiting my acceptance",
            "laboratory",
            _calibrations,
            link("laboratory:calibration_list", status="mine"),
            _calibration_item,
            ("equipment",),
            "Oldest recorded",
            empty="No calibration awaits your acceptance.",
        ),
        Source(
            "reagents",
            "Reagent lots awaiting my release",
            "laboratory",
            _reagents,
            link("laboratory:reagent_list", status="mine"),
            _detail("laboratory:reagent_detail"),
            oldest_label="Oldest recorded",
            empty="No reagent or standard lot awaits your release.",
        ),
    )
}


def _start(day):
    """The first moment of ``day`` in the deployment's time zone."""
    return timezone.make_aware(datetime.combine(day, time.min))


def _moment(value):
    """A waiting_since value as a moment, a date counting from its start."""
    if isinstance(value, datetime):
        return value
    return _start(value)


def _day(value):
    return timezone.localdate(value) if isinstance(value, datetime) else value


def _threshold():
    from planning.models import Waiting
    from planning.services import threshold_days

    return threshold_days(Waiting.REVIEW)


def too_long_filter(source, days, today):
    """The rows of ``source`` waiting more than ``days`` calendar days: since a day before
    today less ``days``."""
    cutoff = today - timedelta(days=days)
    return Q(waiting_since__lt=cutoff if source.dated else _start(cutoff))


def installed(keys):
    return [SOURCES[k] for k in keys if apps.is_installed(SOURCES[k].module)]


def rows_of(source, user):
    """The rows of ``source`` for ``user``, built once per page: a queue and Waiting too long
    read the same queryset, so a source that finds its rows in Python (stability pulls, supplier
    results) or asks the reviewer check per method version does it once. Kept on the request's
    user object, which lives as long as the page."""
    built = user.__dict__.setdefault("_reviewer_rows", {})
    if source.key not in built:
        built[source.key] = source.rows(user)
    return built[source.key]


def queue(source, user, today, days, *, parts=None, rows=None):
    """One queue row of ``source``: its count, the oldest it has waited from and, with a
    threshold, the part waiting too long. ``parts`` adds aggregates of its own: {name:
    (filter, text, tone)}."""
    rows = rows_of(source, user) if rows is None else rows
    extra = {
        name: Count("pk", filter=condition) for name, (condition, _, _) in (parts or {}).items()
    }
    if days:
        extra["too_long"] = Count("pk", filter=too_long_filter(source, days, today))
    found = rows.aggregate(n=Count("pk"), oldest=Min("waiting_since"), **extra)
    shown = []
    for name, (_, text, tone) in (parts or {}).items():
        if found[name]:
            shown.append((text.format(n=display_number(found[name])), tone))
    if days and found["too_long"]:
        shown.append((f"{display_number(found['too_long'])} waiting over {_days(days)}", "warning"))
    return Queue(
        source.label,
        found["n"],
        found["oldest"],
        url=source.url,
        parts=tuple(shown),
        oldest_label=source.oldest_label,
        oldest_format="Y-m-d" if source.dated else "Y-m-d H:i T",
        empty=source.empty,
    )


def tests(user, today, now):
    from planning.services import with_due

    source = SOURCES["tests"]
    days = _threshold()
    rows = queue(
        source,
        user,
        today,
        days,
        parts={
            "oos": (Q(conforms=False), "{n} out of specification", "danger"),
            "overdue": (Q(due__lt=today), "{n} overdue", "danger"),
            "due_today": (Q(due=today), "{n} due today", "warning"),
        },
        rows=with_due(rows_of(source, user)),
    )
    return Body([rows])


def _section(*keys):
    def build(user, today, now):
        days = _threshold()
        return Body([queue(source, user, today, days) for source in installed(keys)])

    return build


def oldest_rows(source, user):
    """The OLDEST rows of ``source`` for ``user``, longest waiting first, joined only to what
    their labels read (``source.related``): select_related() without fields would follow every
    non-null foreign key."""
    rows = rows_of(source, user).order_by("waiting_since", "pk")
    if source.related:
        rows = rows.select_related(*source.related)
    return rows[:OLDEST]


def waiting_too_long(user, today, now):
    """The part of every queue waiting longer than the threshold, and the five oldest items
    across the queues with their age."""
    days = _threshold()
    candidates = []
    over = 0
    for source in installed(SOURCES):
        rows = rows_of(source, user)
        if days:
            over += rows.filter(too_long_filter(source, days, today)).count()
        candidates.extend(
            (record.waiting_since, source, record) for record in oldest_rows(source, user)
        )
    candidates.sort(key=lambda found: _moment(found[0]))
    items = []
    for since, source, record in candidates[:OLDEST]:
        age = (today - _day(since)).days
        label, url = source.item(record)
        items.append(
            Item(
                label,
                url,
                _moment(since),
                f"Waiting {_days(age)}" if age else "Waiting since today",
                "warning" if days and age > days else "neutral",
                dated=source.dated,
            )
        )
    if days:
        row = Queue(
            f"Waiting longer than {_days(days)}",
            over,
            tone="warning",
            status="Beyond the attention threshold",
            empty=f"Nothing you may sign has waited longer than {_days(days)}.",
        )
    else:
        row = Queue(
            "Waiting longer than the attention threshold",
            0,
            empty="No attention threshold for review is set, so only ages are shown.",
        )
    return Body([row], items=items, items_title="Oldest waiting", items_when="Waiting since")


def not_mine(user, today, now):
    from analytical.views import REVIEW_MINE, awaiting_review_mine

    found = awaiting_review_mine(user).aggregate(n=Count("pk"), oldest=Min("evaluated_at"))
    return Body(
        [
            Queue(
                "Tests awaiting review whose data I recorded",
                found["n"],
                found["oldest"],
                tone="neutral",
                status="Another reviewer must review them",
                url=link("analytical:test_list", state=REVIEW_MINE),
                oldest_label="Oldest submission",
                oldest_format="Y-m-d H:i T",
                empty="No test awaiting review holds data you recorded.",
            )
        ]
    )


SECTIONS = (
    Section("tests", "Tests to review", "work", REVIEWER, ("analytical", "planning"), tests),
    Section(
        "monitoring",
        "Monitoring samples and isolates",
        "work",
        REVIEWER,
        (),
        _section("monitoring", "test-isolates", "monitoring-isolates"),
    ),
    Section("pulls", "Stability pulls", "work", REVIEWER, ("stability",), _section("pulls")),
    Section("supplier", "Supplier results", "work", REVIEWER, ("quality",), _section("supplier")),
    Section(
        "laboratory",
        "Laboratory records to accept",
        "work",
        REVIEWER,
        ("laboratory",),
        _section("calibrations", "reagents"),
    ),
    Section("waiting", "Waiting too long", "risk", REVIEWER, ("planning",), waiting_too_long),
    Section("not-mine", "Not mine to sign", "risk", REVIEWER, ("analytical",), not_mine),
)
