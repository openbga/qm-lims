"""A quality-system event linked to a lot or to one submission of an analytical test.

A reference can arrive after the decision, for example from a complaint. It never revises
a lot or test, alters eligibility to sign, or substitutes for a hold, an impact assessment
or an investigation's nonconformance.
"""

from datetime import date, datetime
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.models import Exists, OuterRef, Prefetch, Subquery
from django.db.models.functions import Coalesce

from analytical.models import AnalyticalTest
from core.audit import record_event, snapshot
from core.services import require_role
from nonconformances.models import http_url
from nonconformances.services import ONE_LINE

from .models import DEADLINE_KINDS, Lot, QualityEventDeadline, QualityEventLink

STALE = "This link has already been corrected or withdrawn. Review the current links."
NO_RESULT = "There is no submitted result to link. You can link the event to the lot."
CHANGED = "The record changed after this page opened. Review it before linking a quality event."
DUPLICATE = "This event is already linked here. Correct the existing link if needed."
TYPE_CONFLICT = "These links disagree on the event type. Correct the links before using a due date."
STALE_DATE = "The due date changed. Review the latest entry before trying again."
CLEANING = "A cleaning sample's test belongs to no lot: no quality event is linked to it."


def _with_source_lot():
    """Each link has one subject. A test belongs to a lot, a pull or a reassessment."""
    return QualityEventLink.objects.annotate(
        source_lot=Coalesce(
            "lot_id", "test__lot_id", "test__pull__study__lot_id", "test__reassessment__lot_id"
        )
    )


def matching_lot_ids(query):
    """Find current event numbers once across the links, irrespective of the number of lots."""
    return (
        active(_with_source_lot()).filter(number__icontains=query).order_by().values("source_lot")
    )


def active(links):
    return links.filter(replaced_by__isnull=True, withdrawn=False)


def _lock_events():
    # A correction can move between two external records, each shared across lots and tests.
    # The subject lock alone cannot serialize those changes with a deadline revision.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(681270)")


def _same_event(event):
    return active(
        QualityEventLink.objects.filter(system__iexact=event.system, number__iexact=event.number)
    )


def _with_conflicts(rows):
    others = active(
        QualityEventLink.objects.filter(
            system__iexact=OuterRef("system"), number__iexact=OuterRef("number")
        )
    ).exclude(kind=OuterRef("kind"))
    return rows.annotate(type_conflict=Exists(others))


def due_events(today):
    """One current date per external record, with a stable current link to open."""
    links = active(QualityEventLink.objects.filter(deadlines=OuterRef("pk")))
    return (
        _with_conflicts(
            QualityEventDeadline.objects.filter(replaced_by__isnull=True, due_on__lte=today)
        )
        .annotate(current_link=Subquery(links.order_by("pk").values("pk")[:1]))
        .filter(current_link__isnull=False, type_conflict=False)
        .order_by("due_on", "pk")
    )


def deadline_target(link_id):
    link = _with_conflicts(active(QualityEventLink.objects.filter(pk=link_id))).first()
    if not link:
        raise ValidationError(STALE)
    if link.kind not in DEADLINE_KINDS:
        raise ValidationError("Only deviations and corrective actions can have due dates.")
    if link.type_conflict:
        raise ValidationError(TYPE_CONFLICT)
    return link, link.deadlines.filter(replaced_by__isnull=True).first()


@transaction.atomic
def record_deadline(
    *, actor, link_id, expected_deadline, reason, due_on=None, external_revision="", clear=False
):
    """Record what the quality system supplied. A clear is a version too, for stale forms."""
    require_role(actor, "quality")
    actor = get_user_model().objects.select_for_update(no_key=True).get(pk=actor.pk)
    require_role(actor, "quality")
    _lock_events()
    link, prior = deadline_target(link_id)
    if expected_deadline != (prior.pk if prior else 0):
        raise ValidationError(STALE_DATE)
    if clear:
        if not prior or not prior.due_on or due_on is not None:
            raise ValidationError("Clear an existing due date without entering another date.")
    elif not isinstance(due_on, date) or isinstance(due_on, datetime):
        raise ValidationError({"due_on": "Enter the due date from the quality system."})
    revision = (external_revision or "").strip(" ")
    if not ONE_LINE.fullmatch(revision):
        raise ValidationError({"external_revision": "Use one line without control characters."})
    if prior and (prior.due_on, prior.external_revision) == (due_on, revision):
        raise ValidationError("The due date and revision are unchanged.")
    row = QualityEventDeadline(
        kind=link.kind,
        system=link.system,
        number=link.number,
        due_on=due_on,
        external_revision=revision,
        reason=(reason or "").strip(),
        replaces=prior,
        recorded_by=actor,
    )
    row.full_clean()
    row.save()
    row.links.add(*_same_event(link).values_list("pk", flat=True))
    action = "cleared" if clear else "updated" if prior else "recorded"
    record_event(
        actor=actor,
        action=f"quality_event.deadline_{action}",
        obj=row,
        # This entry can later be shared with a lot the previous version never covered.
        # Keep the full prior evidence on its own immutable entry and audit event.
        before={"id": prior.pk} if prior else None,
        after=snapshot(row),
        reason=row.reason,
    )
    return row


def panel(subject):
    """Current links and complete history for an authorized lot or test page."""
    if isinstance(subject, Lot):
        links = _with_source_lot().filter(source_lot=subject.pk)
    else:
        links = QualityEventLink.objects.filter(test=subject)
    # A history item needs only the lot number, test code and the person's display name.
    history = list(
        _with_conflicts(links)
        .prefetch_related(
            Prefetch(
                "deadlines",
                queryset=QualityEventDeadline.objects.select_related("recorded_by").defer(
                    "recorded_by__password"
                ),
                to_attr="date_entries",
            )
        )
        .select_related("recorded_by", "test", "lot")
        .defer(
            "lot__disposition_evidence",
            "test__requirement",
            "test__review_evidence",
            "test__not_completed_record",
            "test__assay_result",
            "recorded_by__password",
        )
    )
    replaced = {row.replaces_id for row in history}
    current = [row for row in history if not row.withdrawn and row.pk not in replaced]
    for row in current:
        row.allows_deadline = row.kind in DEADLINE_KINDS
        row.deadline = row.date_entries[-1] if row.date_entries else None
    data = {"current": current, "history": history}
    entries = {entry.pk: entry for row in history for entry in row.date_entries}
    if entries:
        data["deadlines"] = [entries[key] for key in sorted(entries)]
    return data


def _check_reference(row):
    errors = {}
    for name in ("system", "number", "external_revision"):
        if not ONE_LINE.fullmatch(getattr(row, name)):
            errors[name] = "Use one line without control characters."
    if row.link:
        try:
            http_url(row.link)
            if not ONE_LINE.fullmatch(row.link) or "\\" in row.link:
                raise ValueError
            if urlsplit(row.link).username is not None:
                errors["link"] = "Give the address without a user name or password."
        except ValidationError, ValueError:
            errors["link"] = "Give an address that starts with https:// or http://."
    if errors:
        raise ValidationError(errors)


def _reference(row):
    return row.kind, row.system, row.number, row.external_revision, row.link


@transaction.atomic
def record_link(
    *,
    actor,
    subject,
    expected_revision,
    reason,
    kind="",
    system="",
    number="",
    external_revision="",
    link="",
    replaces=None,
    withdraw=False,
):
    """Serialize changes on the subject. Only the exact, still current link can be replaced."""
    require_role(actor, "quality")
    # As in quality.services, serialize with role changes while allowing foreign-key checks.
    actor = get_user_model().objects.select_for_update(no_key=True).get(pk=actor.pk)
    require_role(actor, "quality")
    if not isinstance(subject, Lot | AnalyticalTest):
        raise ValidationError("Link a quality event to a lot or an analytical result.")
    if isinstance(subject, AnalyticalTest) and subject.cleaning_sample_id is not None:
        # A cleaning verification names its investigation in the site's quality system on
        # the verification, never on a lot.
        raise ValidationError(CLEANING)
    subject = type(subject).objects.select_for_update().get(pk=subject.pk)
    if subject.revision != expected_revision:
        raise ValidationError(CHANGED)
    _lock_events()
    is_test = isinstance(subject, AnalyticalTest)
    target = {"test": subject} if is_test else {"lot": subject}
    current = active(QualityEventLink.objects.filter(**target))
    prior = None
    if replaces is not None:
        prior = current.filter(pk=replaces).first()
        if prior is None:
            raise ValidationError(STALE)
    if withdraw:
        if prior is None:
            raise ValidationError(STALE)
        kind, system, number, external_revision, link = _reference(prior)
    if prior:
        revision, evaluated_at, result = prior.subject_revision, prior.evaluated_at, prior.result
    else:
        revision = subject.revision
        evaluated_at = subject.evaluated_at if is_test else None
        result = subject.reportable_with_unit if is_test else ""
        if is_test and (not evaluated_at or not result):
            raise ValidationError(NO_RESULT)

    row = QualityEventLink(
        **target,
        subject_revision=revision,
        result=result,
        evaluated_at=evaluated_at,
        kind=kind,
        system=(system or "").strip(" "),
        number=(number or "").strip(" "),
        external_revision=(external_revision or "").strip(" "),
        link=(link or "").strip(" "),
        replaces=prior,
        withdrawn=withdraw,
        reason=(reason or "").strip(),
        recorded_by=actor,
    )
    _check_reference(row)
    row.full_clean()
    if not withdraw:
        if prior and _reference(prior) == _reference(row):
            raise ValidationError("The correction changes nothing.")
        if (
            current.filter(
                system__iexact=row.system, number__iexact=row.number, evaluated_at=evaluated_at
            )
            .exclude(pk=replaces)
            .exists()
        ):
            raise ValidationError(DUPLICATE)
    # Look before superseding the prior link so a same-event correction retains its date.
    inherited = None
    if not withdraw and row.kind in DEADLINE_KINDS:
        inherited = QualityEventDeadline.objects.filter(
            replaced_by__isnull=True, links__in=_same_event(row).filter(kind=row.kind)
        ).first()
    row.save()
    after = snapshot(row)
    if inherited:
        inherited.links.add(row)
        after["inherited_deadline"] = inherited.pk
    action = "withdrawn" if withdraw else "corrected" if prior else "recorded"
    record_event(
        actor=actor,
        action=f"quality_event.link_{action}",
        obj=row,
        before=snapshot(prior) if prior else None,
        after=after,
        reason=row.reason,
    )
    return row
