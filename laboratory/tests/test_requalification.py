"""The signed requalification of a reagent or reference standard lot: recorded with its evidence
by an analyst or quality person, approved with a signature by a quality person who did not
record it, or withdrawn; the new last day of use holds from the approval, checks made for an
earlier moment keep the dates in force then, and solutions prepared from the lot keep their
own last day (synthetic data only)."""

from datetime import datetime, time, timedelta

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, ProgrammingError, connection, transaction
from django.utils import timezone

from core.models import AuditEvent, ElectronicSignature
from laboratory import services
from laboratory.eligibility import (
    last_day_at,
    reagent_eligibility,
    reagent_filter,
    reagent_fitness,
    reagent_status,
)
from laboratory.models import ReagentLot, Requalification

from .helpers import (
    PIN,
    make_reagent,
    make_solution,
    qualify_analyst,
    release_lot,
    run_interleaved,
)

pytestmark = pytest.mark.django_db(transaction=True)


def today():
    return timezone.localdate()


def start_of(day):
    return timezone.make_aware(datetime.combine(day, time(0, 0)))


def end_of(day):
    return timezone.make_aware(datetime.combine(day, time(23, 59)))


def fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def expired_lot(people, identifier="STD-OLD", days_ago=1, **overrides):
    """A reference standard released ten days ago whose expiry date was ``days_ago`` days ago
    (yesterday by default)."""
    lot = make_reagent(
        people,
        identifier,
        kind="reference_standard",
        received_on=today() - timedelta(days=30),
        expiry_days=-days_ago,
        release=False,
        **overrides,
    )
    moment = start_of(today() - timedelta(days=10)) + timedelta(hours=9)
    real_now, real_localdate = timezone.now, timezone.localdate
    timezone.now = lambda: moment
    timezone.localdate = lambda *args, **kwargs: moment.date()
    try:
        return release_lot(people, lot)
    finally:
        timezone.now, timezone.localdate = real_now, real_localdate


def record(people, lot, who="analyst", days=180, **overrides):
    values = {
        "tested_on": today(),
        "procedure": "SOP-RS-012 v3, requalification of secondary standards",
        "evidence": "Assay 99.6 % against primary standard PRS-7 (limit 98.0–102.0 %); "
        "identity by IR conforms; worksheet WS-2026-118.",
        "new_last_use_on": today() + timedelta(days=days),
        "expected_revision": fresh(lot).revision,
    }
    values.update(overrides)
    return services.record_requalification(actor=people[who], reagent=fresh(lot), **values)


def approve(people, requalification, who="quality", pin=PIN, reason="Evidence meets SOP-RS-012"):
    requalification = fresh(requalification)
    return services.approve_requalification(
        actor=people[who],
        pin=pin,
        requalification=requalification,
        expected_revision=requalification.revision,
        lot_revision=fresh(requalification.lot).revision,
        reason=reason,
    )


def withdraw(people, requalification, who="analyst", reason="Recorded against the wrong lot"):
    requalification = fresh(requalification)
    return services.withdraw_requalification(
        actor=people[who],
        requalification=requalification,
        expected_revision=requalification.revision,
        reason=reason,
    )


def use(people, lot, context_id=1):
    return services.authorize_use(
        actor=people["analyst"],
        context_type="quality.sample",
        context_id=context_id,
        activity="HPLC-ASSAY",
        reagents=[fresh(lot)],
        reason="Assay run",
    )


# --- Recording ---------------------------------------------------------------------------------


def test_an_analyst_records_the_evidence_and_nothing_changes_until_approval(people):
    lot = expired_lot(people)
    assert reagent_status(fresh(lot), today()) == ("Expired", "danger")
    requalification = record(people, lot)
    assert requalification.state == Requalification.State.PROPOSED
    assert requalification.recorded_by == people["analyst"]
    assert requalification.previous_last_use_on is None
    # The lot is unchanged: still expired, same revision, not usable.
    after = fresh(lot)
    assert after.revision == lot.revision and after.last_use_on == lot.last_use_on
    assert after.requalified_until is None and not reagent_eligibility(after).ok
    event = AuditEvent.objects.get(
        action="reagent.requalification_recorded", object_id=str(requalification.pk)
    )
    assert event.actor == people["analyst"]
    assert event.after["new_last_use_on"] == (today() + timedelta(days=180)).isoformat()
    assert event.after["last_use_on"] == lot.last_use_on.isoformat()
    assert list(reagent_filter(ReagentLot.objects.all(), "requalification")) == [after]
    # A quality person records one too; the reviewer, auditor and admin do not.
    withdraw(people, requalification)
    for who in ("reviewer", "auditor", "admin"):
        with pytest.raises(PermissionDenied):
            record(people, lot, who=who)
    assert record(people, lot, who="quality").recorded_by == people["quality"]


def test_what_a_requalification_states_is_checked_when_it_is_recorded(people):
    lot = expired_lot(people)
    with pytest.raises(ValidationError, match="procedure"):
        record(people, lot, procedure="  ")
    with pytest.raises(ValidationError, match="tested or examined"):
        record(people, lot, evidence="")
    with pytest.raises(ValidationError, match="future"):
        record(people, lot, tested_on=today() + timedelta(days=1))
    with pytest.raises(ValidationError, match="not tested before"):
        record(people, lot, tested_on=lot.received_on - timedelta(days=1))
    # Later than the last day of use in force, never before today, at most ten years ahead.
    with pytest.raises(ValidationError, match="sets a later day"):
        record(people, lot, new_last_use_on=lot.last_use_on)
    long_expired = expired_lot(people, "STD-LONG", days_ago=5)
    with pytest.raises(ValidationError, match="before today"):
        record(people, long_expired, days=-2)
    with pytest.raises(ValidationError, match="ten years"):
        record(people, lot, days=services.REQUALIFICATION_DAYS_MAX + 1)
    with pytest.raises(ValidationError, match="changed since"):
        record(people, lot, expected_revision=lot.revision - 1)
    assert not Requalification.objects.exists()
    # The day itself is the earliest allowed for an expired lot.
    assert record(people, lot, days=0).new_last_use_on == today()


def test_only_a_released_reagent_or_standard_in_use_is_requalified(people):
    waiting = make_reagent(people, "RG-WAIT", release=False)
    with pytest.raises(ValidationError, match="awaits release"):
        record(people, waiting)
    solution = make_solution(people, "PREP-RQ", parent=make_reagent(people, "RG-SRC"))
    with pytest.raises(ValidationError, match="prepared solution is not requalified"):
        record(people, solution)
    used_up = make_reagent(people, "RG-UP")
    services.use_up_reagent(
        actor=people["analyst"], reagent=used_up, expected_revision=used_up.revision, reason="Empty"
    )
    with pytest.raises(ValidationError, match="used-up lot"):
        record(people, used_up)
    rejected = make_reagent(people, "RG-REJ")
    services.reject_reagent(actor=people["analyst"], reagent=rejected, reason="Damaged")
    with pytest.raises(ValidationError, match="rejected lot"):
        record(people, rejected)
    # A lot not yet expired can be requalified ahead of its last day.
    current = make_reagent(people, "RG-CURRENT", expiry_days=20)
    assert record(people, current, days=200).lot == current


def test_one_requalification_of_a_lot_awaits_approval_at_a_time(people):
    lot = expired_lot(people)
    first = record(people, lot)
    with pytest.raises(ValidationError, match="already awaits approval"):
        record(people, lot, who="quality")
    with pytest.raises(IntegrityError), transaction.atomic():
        Requalification.objects.create(
            lot=lot,
            tested_on=today(),
            procedure="SOP",
            evidence="Synthetic",
            new_last_use_on=today() + timedelta(days=9),
            recorded_by=people["quality"],
        )
    withdraw(people, first)
    assert record(people, lot, who="quality").state == Requalification.State.PROPOSED


# --- Approval ----------------------------------------------------------------------------------


def test_quality_approves_with_a_signature_and_the_lot_is_used_until_the_new_day(people):
    lot = expired_lot(people)
    old_day = lot.last_use_on
    requalification = record(people, lot)
    qualify_analyst(people, people["analyst"])
    with pytest.raises(services.UseBlocked, match="expired"):
        use(people, lot)
    approved = approve(people, requalification)
    assert approved.state == Requalification.State.APPROVED
    assert approved.approved_by == people["quality"]
    assert approved.previous_last_use_on == old_day
    after = fresh(lot)
    assert after.last_use_on == today() + timedelta(days=180)
    assert after.requalified_until == after.last_use_on
    assert after.requalified_at == approved.approved_at
    assert after.revision == lot.revision + 1
    assert after.expiry_date == lot.expiry_date  # the lot keeps its own dates
    assert after.last_use_set_by == "requalified"
    assert reagent_status(after, today()) == ("Released", "success")
    signature = ElectronicSignature.objects.get(
        object_type="laboratory.requalification", object_id=str(approved.pk)
    )
    assert signature.meaning == "requalified" and signature.signer == people["quality"]
    event = AuditEvent.objects.get(action="reagent.requalified", object_id=str(lot.pk))
    assert event.before["last_use_on"] == old_day.isoformat()
    assert event.after["last_use_on"] == after.last_use_on.isoformat()
    assert event.reason == "Evidence meets SOP-RS-012"
    # Now usable, and the use keeps the requalification it relied on.
    finding = reagent_eligibility(after)
    assert finding.ok and finding.evidence["requalification"] == approved.pk
    (used,) = use(people, lot)
    assert used.eligibility["requalification"] == approved.pk
    assert used.eligibility["last_use_on"] == after.last_use_on.isoformat()
    assert not list(reagent_filter(ReagentLot.objects.all(), "requalification"))


def test_whoever_recorded_it_never_approves_it_whatever_roles_they_hold(people):
    lot = expired_lot(people)
    both = people["quality2"]
    both.groups.add(Group.objects.get_or_create(name="analyst")[0])
    requalification = record(people, lot, who="quality2")
    with pytest.raises(PermissionDenied, match="recorded this requalification"):
        approve(people, requalification, who="quality2")
    for who in ("analyst", "reviewer"):
        with pytest.raises(PermissionDenied):
            approve(people, requalification, who=who)
    assert fresh(requalification).state == Requalification.State.PROPOSED
    assert fresh(lot).requalified_until is None
    assert not ElectronicSignature.objects.filter(object_type="laboratory.requalification")
    assert approve(people, requalification).approved_by == people["quality"]


def test_a_wrong_pin_or_a_stale_page_signs_nothing(people):
    lot = make_reagent(people, "RG-STALE", kind="reference_standard", in_use_days=30)
    requalification = record(people, lot, days=365)
    with pytest.raises(ValidationError):
        approve(people, requalification, pin="00000000")
    assert AuditEvent.objects.filter(action="signature.denied", actor=people["quality"]).exists()
    # The lot was opened after the page was shown: its revision moved, the approval is refused.
    stale_lot = fresh(lot).revision
    services.open_reagent(
        actor=people["analyst"],
        reagent=lot,
        opened_on=today(),
        expected_revision=fresh(lot).revision,
    )
    requalification = fresh(requalification)
    with pytest.raises(ValidationError, match="lot changed"):
        services.approve_requalification(
            actor=people["quality"],
            pin=PIN,
            requalification=requalification,
            expected_revision=requalification.revision,
            lot_revision=stale_lot,
            reason="Approve",
        )
    with pytest.raises(ValidationError, match="Record changed"):
        services.approve_requalification(
            actor=people["quality"],
            pin=PIN,
            requalification=requalification,
            expected_revision=requalification.revision - 1,
            lot_revision=fresh(lot).revision,
            reason="Approve",
        )
    assert fresh(requalification).state == Requalification.State.PROPOSED
    assert fresh(lot).requalified_until is None


def test_a_rejection_or_used_up_record_withdraws_the_requalification_awaiting(people):
    lot = expired_lot(people)
    requalification = record(people, lot)
    services.use_up_reagent(
        actor=people["reviewer"], reagent=lot, expected_revision=fresh(lot).revision, reason="Empty"
    )
    closed = fresh(requalification)
    assert closed.state == Requalification.State.WITHDRAWN
    assert closed.withdrawn_by == people["reviewer"]
    assert closed.withdrawal_reason == "The lot was recorded as used up."
    assert AuditEvent.objects.filter(
        action="reagent.requalification_withdrawn", object_id=str(closed.pk)
    ).exists()
    with pytest.raises(ValidationError, match="no longer awaits approval"):
        approve(people, requalification)
    other = expired_lot(people, "STD-REJ")
    pending = record(people, other)
    services.reject_reagent(actor=people["analyst"], reagent=other, reason="Container cracked")
    assert fresh(pending).withdrawal_reason == "The lot was rejected."
    # A lot that was used is rejected with quality's signature, which withdraws it too.
    used = make_reagent(people, "RG-USED", kind="reference_standard")
    qualify_analyst(people, people["analyst"])
    use(people, used)
    waiting = record(people, used)
    services.reject_used_reagent(
        actor=people["quality"],
        pin=PIN,
        reagent=fresh(used),
        expected_revision=fresh(used).revision,
        reason="Found degraded",
    )
    assert fresh(waiting).state == Requalification.State.WITHDRAWN
    assert fresh(waiting).withdrawn_by == people["quality"]
    assert not ReagentLot.objects.filter(requalified_until__isnull=False).exists()


def test_the_lot_is_checked_again_when_the_approval_is_signed(people, monkeypatch):
    lot = expired_lot(people)
    requalification = record(people, lot, days=0)
    # Signed the next day, the new day is already past: refused, nothing changes.
    tomorrow = today() + timedelta(days=1)
    monkeypatch.setattr(timezone, "localdate", lambda *args, **kwargs: tomorrow)
    refusal = services.requalification_refusal(fresh(lot), requalification.new_last_use_on)
    assert "before today" in refusal
    with pytest.raises(ValidationError, match="before today"):
        approve(people, requalification)
    monkeypatch.undo()
    assert fresh(requalification).state == Requalification.State.PROPOSED
    assert fresh(lot).requalified_until is None
    # An approval is signed once.
    third = expired_lot(people, "STD-ONCE")
    signed = approve(people, record(people, third))
    with pytest.raises(ValidationError, match="no longer awaits approval"):
        approve(people, signed, who="quality2")
    with pytest.raises(PermissionDenied):
        approve(people, record(people, expired_lot(people, "STD-ADMIN")), who="admin")


# --- Withdrawal --------------------------------------------------------------------------------


def test_the_recorder_or_quality_withdraws_with_a_reason(people):
    lot = expired_lot(people)
    requalification = record(people, lot)
    with pytest.raises(PermissionDenied, match="Only the person who recorded"):
        withdraw(people, requalification, who="analyst2")
    with pytest.raises(PermissionDenied):
        withdraw(people, requalification, who="reviewer")
    with pytest.raises(ValidationError, match="why"):
        withdraw(people, requalification, reason=" ")
    withdrawn = withdraw(people, requalification, who="quality")
    assert withdrawn.state == Requalification.State.WITHDRAWN
    assert withdrawn.withdrawn_by == people["quality"] and withdrawn.revision == 2
    assert AuditEvent.objects.get(
        action="reagent.requalification_withdrawn", object_id=str(withdrawn.pk)
    ).reason == ("Recorded against the wrong lot")
    with pytest.raises(ValidationError, match="no longer awaits approval"):
        approve(people, withdrawn)
    with pytest.raises(ValidationError, match="no longer awaits approval"):
        withdraw(people, withdrawn)
    assert fresh(lot).requalified_until is None
    own = record(people, lot)
    assert withdraw(people, own).withdrawn_by == people["analyst"]


# --- Dates in force at a moment -----------------------------------------------------------------


def test_a_check_for_a_moment_before_the_approval_keeps_the_dates_in_force_then(people):
    lot = expired_lot(people)
    old_day = lot.last_use_on
    approved = approve(people, record(people, lot))
    after = fresh(lot)
    before = approved.approved_at - timedelta(seconds=1)
    # What was refused stays refused: before the approval the lot was past its last day.
    assert last_day_at(after, before).day == old_day
    assert last_day_at(after, before).set_by == "expiry"
    assert not reagent_eligibility(after, before).ok
    reasons, rejected = reagent_fitness(after, before)
    assert reasons == [f"Its last day of use was {old_day.isoformat()}."] and rejected == []
    # On its old last day it was fit; from the approval it is fit again.
    assert reagent_fitness(after, end_of(old_day)) == ([], [])
    assert reagent_fitness(after, approved.approved_at) == ([], [])
    now = last_day_at(after)
    assert (now.day, now.set_by, now.requalification) == (
        after.last_use_on,
        "requalified",
        approved,
    )
    # A second requalification moves the day again; the first still holds for its period.
    later = approve(people, record(people, lot, days=400), who="quality2")
    latest = fresh(lot)
    assert latest.last_use_on == today() + timedelta(days=400)
    assert last_day_at(latest, approved.approved_at).requalification == approved
    assert last_day_at(latest).requalification == later
    assert later.previous_last_use_on == after.last_use_on


def test_solutions_keep_their_own_last_day_and_later_ones_follow_the_new_day(people):
    lot = make_reagent(people, "STD-SRC", kind="reference_standard", expiry_days=10)
    before = make_solution(people, "WS-BEFORE", parent=lot)
    assert before.last_use_on == lot.last_use_on
    approved = approve(people, record(people, lot, days=90))
    assert fresh(before).last_use_on == lot.last_use_on
    assert fresh(before).expiry_date == lot.last_use_on
    assert reagent_eligibility(fresh(before)).ok
    after = make_solution(people, "WS-AFTER", parent=lot)
    assert after.last_use_on == today() + timedelta(days=90)
    assert after.components.get().source_last_use_on == today() + timedelta(days=90)
    assert approved.state == Requalification.State.APPROVED


def test_a_preparation_dated_before_the_approval_is_bound_by_the_dates_then(people):
    lot = expired_lot(people)
    old_day = lot.last_use_on
    approve(people, record(people, lot))
    # Dated on the old last day: the lot was fit, and the solution ends with it that day.
    dated = make_solution(people, "WS-DATED", parent=lot, received_on=old_day, release=False)
    assert dated.last_use_on == old_day
    assert dated.components.get().source_last_use_on == old_day
    # Dated today, after the approval: the new day holds.
    assert make_solution(people, "WS-TODAY", parent=lot).last_use_on > old_day


def test_the_in_use_period_still_ends_a_lot_opened_after_its_requalification(people):
    lot = make_reagent(people, "STD-IU", kind="reference_standard", in_use_days=10, expiry_days=5)
    approve(people, record(people, lot, days=100))
    unopened = fresh(lot)
    assert unopened.last_use_on == today() + timedelta(days=100)
    opened = services.open_reagent(
        actor=people["analyst"],
        reagent=lot,
        opened_on=today(),
        expected_revision=unopened.revision,
    )
    assert opened.last_use_on == today() + timedelta(days=9)
    assert fresh(lot).last_use_set_by == "in_use"
    assert last_day_at(fresh(lot)).day == opened.last_use_on


def test_a_lot_opened_before_its_requalification_takes_the_new_day(people):
    lot = make_reagent(
        people,
        "STD-OPEN",
        kind="reference_standard",
        in_use_days=10,
        received_on=today() - timedelta(days=30),
        expiry_days=100,
    )
    services.open_reagent(
        actor=people["analyst"],
        reagent=lot,
        opened_on=today() - timedelta(days=20),
        expected_revision=fresh(lot).revision,
    )
    assert fresh(lot).last_use_on == today() - timedelta(days=11)
    assert fresh(lot).in_use_ends_first
    approved = approve(people, record(people, lot, days=30))
    after = fresh(lot)
    assert after.last_use_on == today() + timedelta(days=30) < after.expiry_date
    assert after.last_use_set_by == "requalified"
    assert last_day_at(after).day == after.last_use_on
    assert last_day_at(after, approved.approved_at - timedelta(seconds=1)).set_by == "in_use"


def test_a_use_waiting_on_the_lot_sees_the_approved_day(people, monkeypatch):
    lot = expired_lot(people)
    requalification = fresh(record(people, lot))
    qualify_analyst(people, people["analyst"])
    outcome = run_interleaved(
        monkeypatch,
        services,
        "record_event",
        lambda: services.approve_requalification(
            actor=people["quality"],
            pin=PIN,
            requalification=requalification,
            expected_revision=requalification.revision,
            lot_revision=fresh(lot).revision,
            reason="Evidence meets the procedure",
        ),
        lambda: use(people, lot, context_id=7),
    )
    assert isinstance(outcome["first"], Requalification), outcome
    (used,) = outcome["second"]
    assert used.eligibility["requalification"] == requalification.pk


# --- Database guards ----------------------------------------------------------------------------


def test_the_database_keeps_requalifications_and_the_lot_dates_they_set(people):
    lot = expired_lot(people)
    requalification = record(people, lot)
    approved = approve(people, requalification)
    after = fresh(lot)
    changes = [
        # The lot's requalified day never moves earlier, is never cleared, comes whole.
        lambda: ReagentLot.objects.filter(pk=lot.pk).update(
            requalified_until=after.requalified_until - timedelta(days=1),
            requalified_at=timezone.now(),
            revision=after.revision + 1,
        ),
        lambda: ReagentLot.objects.filter(pk=lot.pk).update(
            requalified_until=None, requalified_at=None, revision=after.revision + 1
        ),
        lambda: ReagentLot.objects.filter(pk=lot.pk).update(
            requalified_at=None, revision=after.revision + 1
        ),
        # What a requalification records never changes; it is never deleted or reopened.
        lambda: Requalification.objects.filter(pk=approved.pk).update(
            evidence="Changed", revision=approved.revision + 1
        ),
        lambda: Requalification.objects.filter(pk=approved.pk).update(
            new_last_use_on=today() + timedelta(days=999), revision=approved.revision + 1
        ),
        lambda: Requalification.objects.filter(pk=approved.pk).delete(),
        lambda: Requalification.objects.filter(pk=approved.pk).update(
            state="withdrawn",
            previous_last_use_on=None,
            approved_by=None,
            approved_at=None,
            withdrawn_by=people["analyst"],
            withdrawn_at=timezone.now(),
            withdrawal_reason="Late",
            revision=approved.revision + 1,
        ),
        # The requalified day moves later only with a later moment.
        lambda: ReagentLot.objects.filter(pk=lot.pk).update(
            requalified_until=after.requalified_until + timedelta(days=5),
            requalified_at=after.requalified_at - timedelta(seconds=1),
            revision=after.revision + 1,
        ),
        # A requalification is inserted awaiting approval.
        lambda: Requalification.objects.create(
            lot=lot,
            tested_on=today(),
            procedure="SOP",
            evidence="Synthetic",
            new_last_use_on=today() + timedelta(days=500),
            recorded_by=people["analyst"],
            state="approved",
            previous_last_use_on=today(),
            approved_by=people["quality"],
            approved_at=timezone.now(),
        ),
    ]
    for change in changes:
        with pytest.raises((DatabaseError, IntegrityError)), transaction.atomic():
            change()
    assert fresh(lot).requalified_until == after.requalified_until
    assert fresh(approved).evidence == approved.evidence


def test_the_database_refuses_an_approval_the_lot_does_not_carry_or_a_self_approval(people):
    lot = expired_lot(people)
    pending = record(people, lot)
    approval = {
        "state": "approved",
        "previous_last_use_on": lot.last_use_on,
        "approved_by": people["quality"],
        "approved_at": timezone.now(),
        "revision": pending.revision + 1,
    }
    with pytest.raises(DatabaseError), transaction.atomic():
        Requalification.objects.filter(pk=pending.pk).update(**approval)
    # The lot carrying it, but approved by its recorder: the check constraint refuses it.
    with pytest.raises(IntegrityError), transaction.atomic():
        ReagentLot.objects.filter(pk=lot.pk).update(
            requalified_until=pending.new_last_use_on,
            requalified_at=approval["approved_at"],
            revision=lot.revision + 1,
        )
        Requalification.objects.filter(pk=pending.pk).update(
            **{**approval, "approved_by": people["analyst"]}
        )
    # Only a released reagent or standard in use: not a prepared solution, a lot awaiting
    # release or a used-up lot.
    solution = make_solution(people, "WS-GUARD", parent=make_reagent(people, "RG-GUARD"))
    waiting = make_reagent(people, "RG-WAITING", release=False)
    used_up = make_reagent(people, "RG-EMPTY")
    services.use_up_reagent(
        actor=people["analyst"], reagent=used_up, expected_revision=used_up.revision, reason="Empty"
    )
    for target in (solution, waiting, fresh(used_up)):
        with pytest.raises((DatabaseError, IntegrityError)), transaction.atomic():
            ReagentLot.objects.filter(pk=target.pk).update(
                requalified_until=today() + timedelta(days=500),
                requalified_at=timezone.now(),
                revision=target.revision + 1,
            )
        assert fresh(target).requalified_until is None
    with pytest.raises(DatabaseError), transaction.atomic():
        Requalification.objects.create(
            lot=solution,
            tested_on=today(),
            procedure="SOP",
            evidence="Synthetic",
            new_last_use_on=today() + timedelta(days=500),
            recorded_by=people["analyst"],
        )
    assert fresh(pending).state == Requalification.State.PROPOSED


def test_the_previous_release_still_records_a_lot_and_the_old_source_column_is_gone(people):
    """While a deployment migrates, the previous release inserts lots without the
    requalification columns; the single source-lot column of releases before 0009 is gone."""
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO laboratory_reagentlot (
              identifier, kind, name, supplier, lot_number, received_on, expiry_date,
              purity_unit, preparation_note, certificate_ref, certificate_url,
              recorded_by_id, recorded_at, state, revision
            ) VALUES (
              'RG-PREV', 'reagent', 'Synthetic buffer', 'Synthetic Supply', 'B-PREV', %s, %s,
              '', '', '', '', %s, now(), 'received', 1
            ) RETURNING id
            """,
            [today(), today() + timedelta(days=5), people["analyst"].pk],
        )
        (lot_id,) = cursor.fetchone()
    lot = ReagentLot.objects.get(pk=lot_id)
    assert lot.requalified_until is None and lot.requalified_at is None
    assert lot.last_use_on == today() + timedelta(days=5)
    with pytest.raises(ProgrammingError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SELECT parent_id FROM laboratory_reagentlot")


def test_the_python_reading_agrees_with_the_database(people):
    """``last_day_at`` (now) and the generated column agree for each way a day is set."""
    lots = [
        make_reagent(people, "RG-PLAIN"),
        make_reagent(people, "RG-IU-OPEN", in_use_days=5),
        expired_lot(people, "STD-RQ"),
    ]
    services.open_reagent(
        actor=people["analyst"],
        reagent=lots[1],
        opened_on=today(),
        expected_revision=fresh(lots[1]).revision,
    )
    approve(people, record(people, lots[2], days=60))
    for lot in lots:
        lot = fresh(lot)
        assert last_day_at(lot).day == lot.last_use_on, lot.identifier
