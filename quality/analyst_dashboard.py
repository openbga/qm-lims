"""The analyst's dashboard: what do I pick up next, what must I start now, and what stops me
from recording results.

Every queue counts through the function its linked list filters with (the work list's
filter_work, the test list's filter_tests, the lot list's queues, the pull list's filter, the
reminders, the training and qualification lists' filters), so each count is the rows the list
shows when it is opened (planning/tests/test_analyst_dashboard.py). It names only the signed-in
person and records an analyst can already open; turnaround and right first time stay on Figures.
"""

from urllib.parse import urlencode

from django.db.models import Count, Min, Q
from django.urls import reverse

from core.display import display_number

from .role_dashboards import Body, Item, Queue, Section

ANALYST = ("analyst",)
SOONEST = 5  # holding times listed by test


def link(url_name, **params):
    return f"{reverse(url_name)}?{urlencode(params)}"


def work_queue(label, filters, user, today, *, empty):
    """Open tests of the work list's ``filters``, with the part overdue and due today by the work
    list's due date, and the oldest due date."""
    from planning.services import open_work
    from planning.views import filter_work

    found = filter_work(open_work(), filters, user, today).aggregate(
        n=Count("pk"),
        overdue=Count("pk", filter=Q(due__lt=today)),
        due_today=Count("pk", filter=Q(due=today)),
        oldest=Min("due"),
    )
    parts = []
    if found["overdue"]:
        parts.append((f"{display_number(found['overdue'])} overdue", "danger"))
    if found["due_today"]:
        parts.append((f"{display_number(found['due_today'])} due today", "warning"))
    return Queue(
        label,
        found["n"],
        found["oldest"],
        url=link("planning:work_list", **filters),
        parts=tuple(parts),
        oldest_label="Oldest due",
        empty=empty,
    )


def my_tests(user, today, now):
    return Body(
        [
            work_queue(
                "Open tests assigned to me",
                {"analyst": "me", "state": "open"},
                user,
                today,
                empty="No open test is assigned to you.",
            )
        ]
    )


def not_assigned(user, today, now):
    return Body(
        [
            work_queue(
                "Open tests with no analyst",
                {"analyst": "none", "state": "open"},
                user,
                today,
                empty="Every open test has an analyst.",
            )
        ]
    )


def returned(user, today, now):
    from analytical.views import RETURNED_TO_ME, filter_tests

    found = filter_tests(user, RETURNED_TO_ME).aggregate(n=Count("pk"), oldest=Min("returned_at"))
    return Body(
        [
            Queue(
                "Returned to me",
                found["n"],
                found["oldest"],
                tone="warning",
                status="Returned for correction",
                url=link("analytical:test_list", state=RETURNED_TO_ME),
                oldest_label="Oldest return",
                oldest_format="Y-m-d H:i T",
                empty="No test is returned to you for correction.",
            )
        ]
    )


def lots_to_sample(user, today, now):
    from .dashboard import LOT_QUEUES, lot_queue

    empty = {
        "awaiting-sampling": "No lot waits to be sampled.",
        "untested-samples": "Every sample has its tests.",
    }
    queues = []
    for key, tone, status in (
        ("awaiting-sampling", "neutral", "Requirements assigned"),
        ("untested-samples", "neutral", ""),
    ):
        found = lot_queue(key).aggregate(n=Count("pk"), oldest=Min("created_at"))
        queues.append(
            Queue(
                LOT_QUEUES[key],
                found["n"],
                found["oldest"],
                tone=tone,
                status=status,
                url=link("quality:lot_list", queue=key),
                empty=empty[key],
            )
        )
    return Body(queues)


def holding_times(user, today, now):
    from analytical import holding
    from core.holding import lateness_text
    from planning.services import holding_filter, open_work

    ending = holding.awaiting_start(now + holding.ENDS_SOON)
    count = holding_filter(open_work(), now, ending).aggregate(n=Count("pk"))["n"]
    ended = sum(1 for _, held in ending if held.start_by < now)
    items = []
    for test, held in ending[:SOONEST]:
        if held.start_by < now:
            text, tone = held.status(test.state, now)  # "Holding time ended 3 h 05 min ago"
        else:
            text, tone = f"Ends in {lateness_text(held.start_by - now)}", "warning"
        items.append(
            Item(
                f"{test.label} · {test.test_code}",
                reverse("analytical:test_detail", args=[test.pk]),
                held.start_by,
                text,
                tone,
            )
        )
    return Body(
        [
            Queue(
                "Not started, holding time ends within 24 hours",
                count,
                url=link("planning:work_list", holding="soon"),
                parts=((f"{display_number(ended)} ended", "danger"),) if ended else (),
                empty="No test's holding time ends within 24 hours.",
            )
        ],
        items=items,
        items_title="Soonest to start",
    )


def scheduled_samples(user, today, now):
    from planning import reminders
    from stability.models import Pull
    from stability.views import _pull_filter

    queues = []
    for key, label, tone, status, empty in (
        ("overdue", "Pulls overdue", "danger", "Overdue", "No stability pull is overdue."),
        ("due", "Pulls due now", "warning", "Due now", "No stability pull is due now."),
    ):
        found = _pull_filter(Pull.objects.all(), key, today).aggregate(
            n=Count("pk"), oldest=Min("due_date")
        )
        queues.append(
            Queue(
                label,
                found["n"],
                found["oldest"],
                tone=tone,
                status=status,
                url=link("stability:pull_list", status=key),
                empty=empty,
            )
        )
    # The reminders list of monitoring samples within "Today": due now, or missed with no reason.
    samples = reminders.reminders(today, 0, "sampling", user=user)
    queues.append(
        Queue(
            "Monitoring samples due now or missed",
            len(samples),
            min((r.on for r in samples), default=None),
            tone="warning",
            status="Due now or missed",
            url=link("planning:reminders", kind="sampling", within=0),
            empty="No monitoring sample is due now or missed.",
        )
    )
    checks = reminders.reminders(today, 0, "instrument_check", user=user)
    queues.append(
        Queue(
            "Instrument checks due today or overdue",
            len(checks),
            min((r.on for r in checks), default=None),
            tone="danger" if any(r.on < today for r in checks) else "warning",
            status="Due today or overdue",
            url=link("planning:reminders", kind="instrument_check", within=0),
            empty="No instrument check is due today or overdue.",
        )
    )
    return Body(queues)


def training_and_qualifications(user, today, now):
    from laboratory.views import _soon, filter_qualifications, filter_training

    _, soon = _soon()
    training = filter_training({"status": "recorded", "person": "me"}, user).aggregate(
        n=Count("pk"), oldest=Min("completed_on")
    )
    expiring = filter_qualifications(
        {"status": "expiring", "person": "me"}, user, today, soon
    ).aggregate(n=Count("pk"), oldest=Min("valid_until"))
    return Body(
        [
            Queue(
                "Training awaiting my acknowledgement",
                training["n"],
                training["oldest"],
                tone="progress",
                status="Awaiting acknowledgement",
                url=link("laboratory:training_list", status="recorded", person="me"),
                oldest_label="Oldest completed",
                empty="No training record waits for your acknowledgement.",
            ),
            Queue(
                "My qualifications expiring within 30 days",
                expiring["n"],
                expiring["oldest"],
                tone="warning",
                status="Expiring",
                url=link("laboratory:qualification_list", status="expiring", person="me"),
                oldest_label="First last valid day",
                empty="None of your qualifications expires within 30 days.",
            ),
        ]
    )


SECTIONS = (
    Section("my-tests", "My tests", "work", ANALYST, ("planning",), my_tests),
    Section("not-assigned", "Not assigned", "work", ANALYST, ("planning",), not_assigned),
    Section("returned", "Returned for correction", "work", ANALYST, ("analytical",), returned),
    Section(
        "lots",
        "Lots to sample and samples without tests",
        "work",
        ANALYST,
        ("quality", "sampling"),
        lots_to_sample,
    ),
    Section("holding", "Holding times", "work", ANALYST, ("planning",), holding_times),
    Section(
        "scheduled",
        "Scheduled samples and instrument checks",
        "work",
        ANALYST,
        ("stability", "monitoring", "planning", "laboratory"),
        scheduled_samples,
    ),
    Section(
        "training",
        "My training and qualifications",
        "risk",
        ANALYST,
        ("laboratory",),
        training_and_qualifications,
    ),
)
