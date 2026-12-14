"""A quality-system event linked to a lot or to one submission of an analytical test.

A reference can arrive after the decision, for example from a complaint. It never revises
a lot or test, alters eligibility to sign, or substitutes for a hold, an impact assessment
or an investigation's nonconformance.
"""

from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models.functions import Coalesce

from analytical.models import AnalyticalTest
from core.audit import record_event, snapshot
from core.services import require_role
from nonconformances.models import http_url
from nonconformances.services import ONE_LINE

from .models import Lot, QualityEventLink

STALE = "This link has already been corrected or withdrawn. Review the current links."
NO_RESULT = "There is no submitted result to link. You can link the event to the lot."
CHANGED = "The record changed after this page opened. Review it before linking a quality event."
DUPLICATE = "This event is already linked here. Correct the existing link if needed."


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


def panel(subject):
    """Current links and complete history for an authorized lot or test page."""
    if isinstance(subject, Lot):
        links = _with_source_lot().filter(source_lot=subject.pk)
    else:
        links = QualityEventLink.objects.filter(test=subject)
    # A history item needs only the lot number, test code and the person's display name.
    history = list(
        links.select_related("recorded_by", "test", "lot").defer(
            "lot__disposition_evidence",
            "test__requirement",
            "test__review_evidence",
            "test__not_completed_record",
            "test__assay_result",
            "recorded_by__password",
        )
    )
    replaced = {row.replaces_id for row in history}
    return {
        "current": [row for row in history if not row.withdrawn and row.pk not in replaced],
        "history": history,
    }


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
    subject = type(subject).objects.select_for_update().get(pk=subject.pk)
    if subject.revision != expected_revision:
        raise ValidationError(CHANGED)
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
    row.save()
    action = "withdrawn" if withdraw else "corrected" if prior else "recorded"
    record_event(
        actor=actor,
        action=f"quality_event.link_{action}",
        obj=row,
        before=snapshot(prior) if prior else None,
        after=snapshot(row),
        reason=row.reason,
    )
    return row
