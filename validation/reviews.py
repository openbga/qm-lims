"""What the system gathers for a periodic review, read-only.

A periodic review covers a period of whole days in the deployment's time zone that has ended.
Each kind gathers its own evidence from the records:

- An access review lists every account with its roles, state, last sign-in and second factor,
  flags what a reviewer looks at first (an administrator who also holds a laboratory role, a
  superuser, an account with no role or no sign-in in the period, a shared demonstration
  account), the changes administrators made to other people's accounts in the period and the
  decision recorded on each account.
- An audit trail review counts the period's events by action, lists the exceptions a reviewer
  looks at (``CATEGORIES``) and holds the events drawn at random when it was opened.
- A system review lists the release running and the acceptance of the intended use in force, the
  rehearsals performed and the configuration approved in the period, the access and audit trail
  reviews concluded in it and the findings of other reviews still open.

The conclusion freezes this evidence (``gather``) with the review's findings and decisions; its
SHA-256 is bound by the signature. ``token`` is the part a reviewer decides on, so a page left
open while it changed is refused at signing.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db.models import Case, CharField, Count, F, Q, Value, When
from django.db.models.functions import Cast
from django.utils import timezone

from core.models import AuditEvent

FORMAT = "oq.periodic-review/1"
SAMPLE_LIMIT = 50
LONGEST_PERIOD_DAYS = 1100
REVIEWERS = ("quality", "auditor")
READERS = ("quality", "auditor", "admin")
LAB_ROLES = {"analyst", "reviewer", "quality"}

# Approved versions of these records are the laboratory's configuration.
CONFIGURATION_TYPES = (
    "core.ruleset",
    "catalog.specificationrevision",
    "catalog.methodrevision",
    "catalog.methodevidence",
    "sampling.samplingplanrevision",
    "stability.protocol",
    "monitoring.limits",
    "trending.limits",
)


@dataclass(frozen=True)
class Category:
    """A list of exceptions in an audit trail review. ``involves`` is whether a person who acted
    in one of its events took part in what the review covers (a refused signature or a lock is
    reported about a person, not something they did to a record)."""

    key: str
    label: str
    look_for: str
    condition: Q
    involves: bool = True


_OTHERS_ACCOUNT = (
    Q(action__startswith="account.", object_type="accounts.user") & ~Q(object_id=F("actor_text"))
) | Q(action__startswith="announcement.")

CATEGORIES = (
    Category(
        "credentials",
        "Refused signatures and sign-in controls",
        "Repeated refusals for one account, refusals at unusual times and recovery codes used: "
        "they can show a shared or misused credential.",
        Q(
            action__in=[
                "signature.denied",
                "signature.identity_denied",
                "account.two_factor_stopped",
                "account.recovery_code_used",
            ]
        ),
        involves=False,
    ),
    Category(
        "access",
        "Changes to other people's accounts",
        "Each change has a reason and matches an approved request, roles follow the person's "
        "job, and administrators do not also record or approve laboratory work.",
        _OTHERS_ACCOUNT,
    ),
    Category(
        "corrections",
        "Corrections of recorded data",
        "The reason explains each change; corrections made after review or release, and repeated "
        "corrections of one record.",
        Q(action__endswith="corrected"),
    ),
    Category(
        "set_aside",
        "Results returned, invalidated, superseded or not completed",
        "Testing into compliance: a result set aside and followed by a passing repeat, and "
        "invalidations without a supported cause.",
        Q(
            action__in=[
                "test.returned",
                "test.invalidated",
                "test.superseded",
                "signed.not_completed",
                "signed.not completed",
                "contract.report_refused",
                "supplier_result.refused",
                "monitoring_sample.no_reading",
                "pull.missed",
            ]
        ),
    ),
    Category(
        "withdrawn",
        "Withdrawals, cancellations and rejections",
        "Each has a reason, and no record is withdrawn to be recorded again with different "
        "content.",
        Q(action__endswith=".withdrawn")
        | Q(action__endswith=".cancelled")
        | Q(action__in=["signed.rejected", "signed.revoked", "reagent.rejected"]),
    ),
    Category(
        "configuration",
        "Configuration approved, superseded or retired",
        "Each approval matches a change record of the quality system, and approved versions "
        "were not replaced to change a decision already taken.",
        Q(action="signed.approved", object_type__in=CONFIGURATION_TYPES)
        | Q(action__endswith=".superseded")
        | Q(action__endswith=".retired"),
    ),
)
CATEGORY_BY_KEY = {category.key: category for category in CATEGORIES}
INVOLVING = [category.key for category in CATEGORIES if category.involves]


def _category():
    """Each event's list: the first category whose condition it meets, or none. Each event is
    listed once, under the first category it belongs to."""
    return Case(
        *(When(category.condition, then=Value(category.key)) for category in CATEGORIES),
        default=Value(""),
        output_field=CharField(),
    )


# --- Period and events -----------------------------------------------------------------------


def bounds(start, end):
    """The period's first instant and the instant after its last day, in the site's zone."""
    zone = timezone.get_current_timezone()
    return (
        timezone.make_aware(datetime.combine(start, time.min), zone),
        timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), zone),
    )


def _annotated(queryset):
    """Events with the actor's id as text, for comparing it with the record an event is about,
    and the exception list each belongs to."""
    return queryset.annotate(actor_text=Cast("actor_id", CharField())).annotate(
        category=_category()
    )


def events(review):
    """The audit events of the review's period, annotated (``_annotated``)."""
    first, after = bounds(review.period_start, review.period_end)
    return _annotated(AuditEvent.objects.filter(occurred_at__gte=first, occurred_at__lt=after))


def category_events(review, key):
    return events(review).filter(category=key)


def draw_sample(review, reviewer, size):
    """Ids of ``size`` events of the period chosen at random, none of them the reviewer's."""
    if not size:
        return []
    chosen = events(review).exclude(actor=reviewer).order_by("?").values_list("pk", flat=True)
    return [str(pk) for pk in chosen[:size]]


def involvement(review, person):
    """How many events of what the review covers this person acted in: an audit trail review
    covers its exception lists (refused credentials aside); an access review covers the changes
    made to other people's accounts from the period's first day until now, since its decisions
    are on the access people hold now. A system review covers no one's events."""
    if review.kind == "audit_trail":
        return events(review).filter(category__in=INVOLVING, actor=person).count()
    if review.kind == "access":
        first, _ = bounds(review.period_start, review.period_end)
        since = AuditEvent.objects.filter(occurred_at__gte=first, actor=person)
        return _annotated(since).filter(_OTHERS_ACCOUNT).count()
    return 0


def involvement_refusal(review, person):
    """Why this person cannot perform this review, or "". Read once per review object and
    person (a page asks for every account row)."""
    cache = review.__dict__.setdefault("_involvement", {})
    if person.pk not in cache:
        cache[person.pk] = _involvement_refusal(review, person)
    return cache[person.pk]


def _involvement_refusal(review, person):
    count = involvement(review, person)
    if not count:
        return ""
    what = (
        "the exceptions this review lists"
        if review.kind == "audit_trail"
        else "the changes to other people's accounts since the period began"
    )
    return (
        f"You acted in {count} of {what}. The review is performed by someone who took no part in "
        "what it covers: another quality person or an auditor."
    )


def _person(user):
    if user is None:
        return None
    return {"id": user.pk, "username": user.get_username(), "name": user.get_full_name()}


def event_entry(event):
    return {
        "id": str(event.pk),
        "at": event.occurred_at.isoformat(),
        "actor": _person(event.actor),
        "action": event.action,
        "object_type": event.object_type,
        "object_id": event.object_id,
        "reason": event.reason[:500],
    }


# --- Access ----------------------------------------------------------------------------------


def current_decisions(review):
    """{account id: the latest decision recorded on it in this review}."""
    from .models import AccessDecision

    found = {}
    for decision in (
        AccessDecision.objects.filter(review_id=review.pk)
        .select_related("recorded_by", "finding")
        .order_by("pk")
    ):
        found[decision.account_id] = decision
    return found


def _accounts():
    from django_otp.plugins.otp_totp.models import TOTPDevice

    from accounts.models import SecurityKey, SingleSignOnLink
    from core.models import PINCredential

    with_app = set(TOTPDevice.objects.filter(confirmed=True).values_list("user_id", flat=True))
    with_keys = set(SecurityKey.objects.values_list("user_id", flat=True))
    linked = set(SingleSignOnLink.objects.values_list("user_id", flat=True))
    with_pin = set(PINCredential.objects.values_list("user_id", flat=True))
    users = get_user_model().objects.prefetch_related("groups").order_by("username")
    for user in users:
        yield (
            user,
            {
                "second_factor": user.pk in with_app or user.pk in with_keys,
                "single_sign_on": user.pk in linked,
                "pin": user.pk in with_pin,
            },
        )


def flags(entry, first):
    """What a reviewer looks at first on an account, as words."""
    found = []
    roles = set(entry["roles"])
    if "admin" in roles and roles & LAB_ROLES:
        found.append("Administrator with a laboratory role")
    if entry["superuser"]:
        found.append("Superuser")
    if entry["active"] and not roles:
        found.append("No role")
    if entry["active"]:
        if entry["last_login"] is None:
            found.append("Never signed in")
        elif datetime.fromisoformat(entry["last_login"]) < first:
            found.append("No sign-in since the period began")
    if entry["published"]:
        found.append("Shared demonstration account")
    return found


def decision_entry(decision, entry):
    """A decision is current while the account's roles and state are those it recorded, and,
    for a change needed, while its finding is not withdrawn."""
    withdrawn = decision.finding_id is not None and decision.finding.state == "withdrawn"
    current = (
        decision.active == entry["active"]
        and sorted(decision.roles) == entry["roles"]
        and not withdrawn
    )
    return {
        "decision": decision.decision,
        "note": decision.note,
        "finding": decision.finding.number if decision.finding_id else None,
        "by": _person(decision.recorded_by),
        "at": decision.recorded_at.isoformat(),
        "current": current,
    }


def access_evidence(review):
    first, _ = bounds(review.period_start, review.period_end)
    decisions = current_decisions(review)
    accounts = []
    for user, extra in _accounts():
        entry = {
            "id": user.pk,
            "username": user.get_username(),
            "name": user.get_full_name(),
            "active": user.is_active,
            "roles": sorted(group.name for group in user.groups.all()),
            "superuser": user.is_superuser,
            "last_login": user.last_login.isoformat() if user.last_login else None,
            "joined": user.date_joined.isoformat(),
            "published": user.credentials_locked,
            **extra,
        }
        entry["flags"] = flags(entry, first)
        decision = decisions.get(user.pk)
        entry["decision"] = decision_entry(decision, entry) if decision else None
        accounts.append(entry)
    changes = events(review).filter(_OTHERS_ACCOUNT).select_related("actor").order_by("occurred_at")
    return {
        "accounts": accounts,
        "changes": [event_entry(event) for event in changes],
    }


def undecided(evidence):
    """Active accounts with no decision, or whose decision is out of date."""
    return [
        account
        for account in evidence["accounts"]
        if account["active"] and not (account["decision"] and account["decision"]["current"])
    ]


# --- Audit trail -----------------------------------------------------------------------------


def audit_evidence(review):
    period = events(review)
    actions = [
        [row["action"], row["count"]]
        for row in period.values("action").annotate(count=Count("pk")).order_by("-count", "action")
    ]
    listed = {category.key: [] for category in CATEGORIES}
    for pk, key in (
        period.exclude(category="").order_by("occurred_at", "pk").values_list("pk", "category")
    ):
        listed[key].append(str(pk))
    categories = [
        {
            "key": category.key,
            "label": category.label,
            "count": len(listed[category.key]),
            "events": listed[category.key],
        }
        for category in CATEGORIES
    ]
    order = {pk: i for i, pk in enumerate(review.sample)}
    sampled = sorted(
        AuditEvent.objects.filter(pk__in=review.sample).select_related("actor"),
        key=lambda event: order[str(event.pk)],
    )
    return {
        "total": sum(count for _, count in actions),
        "actions": actions,
        "categories": categories,
        "sample": [event_entry(event) for event in sampled],
    }


# --- System ----------------------------------------------------------------------------------


def _verbose(object_type):
    try:
        return str(apps.get_model(object_type)._meta.verbose_name).capitalize()
    except LookupError, ValueError:
        return object_type


def _review_entry(other):
    return {
        "id": other.pk,
        "label": other.label,
        "kind": other.kind,
        "period": [other.period_start.isoformat(), other.period_end.isoformat()],
        "outcome": other.outcome,
        "concluded_at": other.concluded_at.isoformat() if other.concluded_at else None,
        "open_findings": other.findings.filter(state="open").count(),
    }


def finding_entry(finding):
    return {
        "id": finding.pk,
        "label": finding.label,
        "review": finding.review_id,
        "number": finding.number,
        "account": _person(finding.account),
        "description": finding.description,
        "action": finding.action,
        "quality_reference": finding.quality_reference,
        "due_on": finding.due_on.isoformat() if finding.due_on else None,
        "state": finding.state,
        "recorded_by": _person(finding.recorded_by),
        "closure": finding.closure,
        "closed_at": finding.closed_at.isoformat() if finding.closed_at else None,
    }


def system_evidence(review):
    from . import services
    from .models import PeriodicReview, Rehearsal, ReviewFinding

    first, after = bounds(review.period_start, review.period_end)
    release = services.running_release()
    acceptance = services.current_acceptance()
    accepted = None
    if acceptance is not None:
        changes = services.configuration_changes(
            acceptance.configuration, services.configuration_in_force()
        )
        accepted = {
            "id": acceptance.pk,
            "label": acceptance.label,
            "title": acceptance.title,
            "accepted_at": acceptance.accepted_at.isoformat(),
            "accepted_release": acceptance.accepted_release,
            "release_changed": (release != acceptance.accepted_release)
            if release and acceptance.accepted_release
            else None,
            "configuration_changes": len(changes),
        }
    rehearsals = Rehearsal.objects.filter(
        performed_on__gte=review.period_start, performed_on__lte=review.period_end
    ).order_by("performed_on", "pk")
    approvals = (
        events(review)
        .filter(action="signed.approved", object_type__in=CONFIGURATION_TYPES)
        .values("object_type")
        .annotate(count=Count("pk"))
        .order_by("object_type")
    )
    concluded = (
        PeriodicReview.objects.filter(
            state="concluded", concluded_at__gte=first, concluded_at__lt=after
        )
        .exclude(pk=review.pk)
        .defer("evidence")
        .order_by("concluded_at", "pk")
    )
    still_open = (
        ReviewFinding.objects.filter(state="open")
        .exclude(review_id=review.pk)
        .select_related("account", "recorded_by", "review")
        .defer("review__evidence")
        .order_by("review_id", "number")
    )
    return {
        "release": release,
        "acceptance": accepted,
        "rehearsals": [
            {
                "id": item.pk,
                "label": item.label,
                "kind": item.kind,
                "title": item.title,
                "performed_on": item.performed_on.isoformat(),
                "state": item.state,
                "outcome": item.outcome,
            }
            for item in rehearsals
        ],
        "approvals": [
            {
                "object_type": row["object_type"],
                "label": _verbose(row["object_type"]),
                "count": row["count"],
            }
            for row in approvals
        ],
        "reviews": [_review_entry(other) for other in concluded],
        "open_findings": [finding_entry(finding) for finding in still_open],
    }


# --- The whole ---------------------------------------------------------------------------------

GATHER = {"access": access_evidence, "audit_trail": audit_evidence, "system": system_evidence}


def gather(review):
    """The review's evidence as it stands: the kind's own and the review's findings."""
    findings = review.findings.select_related("account", "recorded_by").order_by("number")
    return {
        "format": FORMAT,
        "review": review.pk,
        "kind": review.kind,
        "period": [review.period_start.isoformat(), review.period_end.isoformat()],
        "gathered_at": timezone.now().isoformat(),
        review.kind: GATHER[review.kind](review),
        "findings": [finding_entry(finding) for finding in findings],
    }


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def checksum(evidence):
    return hashlib.sha256(canonical(evidence)).hexdigest()


def token(evidence):
    """The checksum of what the reviewer decides on: the evidence without when it was gathered
    and the accounts' last sign-in and the flags drawn from it, which change while a page is open
    without changing what the review found."""
    decided = {key: value for key, value in evidence.items() if key != "gathered_at"}
    if "access" in decided:
        decided["access"] = {
            **decided["access"],
            "accounts": [
                {key: value for key, value in account.items() if key not in ("last_login", "flags")}
                for account in decided["access"]["accounts"]
            ],
        }
    return checksum(decided)


def active_findings(review):
    return review.findings.exclude(state="withdrawn")
