"""Reagent and standard lots in use: storage condition, opening and in-use period, the last day
of use, used up, a supplier from the register, certificate files and the lot's one status
(synthetic data only)."""

from datetime import datetime, time, timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone

from core.models import AuditEvent
from laboratory import reagent_files, services
from laboratory.eligibility import (
    DUE_SOON_DAYS,
    reagent_eligibility,
    reagent_filter,
    reagent_status,
)
from laboratory.models import ReagentCertificate, ReagentLot
from planning import reminders

from .helpers import (
    PIN,
    make_reagent,
    make_solution,
    qualify_analyst,
    reject_used,
    release_lot,
    run_interleaved,
    synthetic_supplier,
)

pytestmark = pytest.mark.django_db(transaction=True)


def today():
    return timezone.localdate()


def start_of(day):
    return timezone.make_aware(datetime.combine(day, time(0, 0)))


def end_of(day):
    return timezone.make_aware(datetime.combine(day, time(23, 59)))


def fresh(lot):
    return ReagentLot.objects.get(pk=lot.pk)


def open_lot(people, lot, opened_on=None, who="analyst"):
    return services.open_reagent(
        actor=people[who],
        reagent=lot,
        opened_on=opened_on or today(),
        expected_revision=fresh(lot).revision,
    )


def upload(content=b"Synthetic certificate of analysis", name="coa.pdf"):
    return SimpleUploadedFile(name, content, content_type="application/pdf")


# --- Receipt -----------------------------------------------------------------------------------


def test_a_purchased_lot_names_its_supplier_from_the_register_and_its_storage(people):
    supplier = synthetic_supplier(people)
    lot = make_reagent(people, "RG-REG", release=False, in_use_days=30)
    assert lot.registered_supplier == supplier
    assert lot.supplier == supplier.name == lot.supplier_name
    assert lot.storage_condition == "15–25 °C"
    assert lot.last_use_on == lot.expiry_date
    received = AuditEvent.objects.get(action="reagent.received", object_id=str(lot.pk))
    assert received.after["registered_supplier"] == supplier.pk
    assert received.after["in_use_days"] == 30
    assert received.after["last_use_on"] == lot.expiry_date.isoformat()
    with pytest.raises(ValidationError, match="supplier register"):
        make_reagent(people, "RG-NOSUP", registered_supplier=None)
    with pytest.raises(ValidationError, match="storage condition"):
        make_reagent(people, "RG-NOSTORE", storage_condition="  ")
    # A supplier typed by hand is ignored: the register's name is kept.
    typed = make_reagent(people, "RG-TYPED", release=False, supplier="Typed by hand")
    assert typed.supplier == supplier.name


def test_a_prepared_solution_has_no_supplier_no_in_use_period_and_follows_its_source(people):
    source = make_reagent(people, "STD-IU", kind="reference_standard", in_use_days=10)
    with pytest.raises(ValidationError, match="no supplier and no in-use period"):
        make_reagent(
            people,
            "PREP-SUP",
            kind="prepared_solution",
            parent=source,
            registered_supplier=synthetic_supplier(people),
        )
    with pytest.raises(ValidationError, match="no supplier and no in-use period"):
        make_reagent(people, "PREP-IU", kind="prepared_solution", parent=source, in_use_days=5)
    # The source has an in-use period and is not opened: nothing is prepared from it.
    with pytest.raises(ValidationError, match="had not been opened"):
        make_reagent(people, "PREP-0", kind="prepared_solution", parent=source)
    opened = open_lot(people, source, today() - timedelta(days=4))
    assert opened.last_use_on == today() + timedelta(days=5)
    # It cannot outlive the source's last day of use, which is before the source's expiry.
    with pytest.raises(ValidationError, match="outlive"):
        make_reagent(
            people,
            "PREP-LONG",
            kind="prepared_solution",
            parent=source,
            received_on=today(),
            expiry_date=today() + timedelta(days=6),
        )
    prep = make_reagent(
        people,
        "PREP-OK",
        kind="prepared_solution",
        parent=source,
        received_on=today(),
        expiry_date=today() + timedelta(days=5),
    )
    assert prep.registered_supplier is None and prep.supplier == ""
    assert reagent_eligibility(fresh(prep)).ok
    assert not reagent_eligibility(fresh(prep), start_of(today() + timedelta(days=6))).ok
    # A prepared solution is never opened.
    with pytest.raises(ValidationError, match="not opened"):
        open_lot(people, prep)
    # A prepared solution stays apart from purchased lots (identity guard, check constraint).
    with pytest.raises(DatabaseError), transaction.atomic():
        ReagentLot.objects.filter(pk=prep.pk).update(
            registered_supplier=synthetic_supplier(people), revision=prep.revision + 1
        )


# --- Opening and the last day of use -----------------------------------------------------------


def test_the_last_day_of_use_is_the_earlier_of_expiry_and_the_in_use_period(people):
    # Opened 10 days ago with 30 days: the 10th day back is the first, so 19 days remain after
    # today and the last day is 20 days on.
    lot = make_reagent(
        people, "RG-30", in_use_days=30, expiry_days=120, received_on=today() - timedelta(days=30)
    )
    opened = open_lot(people, lot, today() - timedelta(days=10))
    assert opened.last_use_on == today() + timedelta(days=19)
    assert opened.in_use_ends_first
    assert reagent_eligibility(fresh(lot), end_of(opened.last_use_on)).ok
    late = reagent_eligibility(fresh(lot), start_of(opened.last_use_on + timedelta(days=1)))
    assert not late.ok
    assert late.reasons == (
        f"In-use period ended after {opened.last_use_on.isoformat()} (opened "
        f"{opened.opened_on.isoformat()}, 30 days).",
    )
    # A period that would run past the expiry date ends at the expiry date.
    short = make_reagent(people, "RG-SHORT", in_use_days=365, expiry_days=15)
    short = open_lot(people, short)
    assert short.last_use_on == short.expiry_date and not short.in_use_ends_first
    # Without an in-use period, the opening is recorded and the expiry date stays the last day.
    plain = make_reagent(people, "RG-PLAIN", expiry_days=40)
    plain = open_lot(people, plain, today() - timedelta(days=2))
    assert plain.opened_on == today() - timedelta(days=2)
    assert plain.last_use_on == plain.expiry_date


def test_a_lot_with_an_in_use_period_is_used_only_once_its_opening_is_recorded(people):
    lot = make_reagent(people, "RG-SEALED", in_use_days=14)
    finding = reagent_eligibility(fresh(lot))
    assert not finding.ok
    assert finding.reasons == (
        "Lot has an in-use period of 14 days: record the day it was opened before it is used.",
    )
    qualify_analyst(people, people["analyst"])
    analyst = people["analyst"]
    with pytest.raises(services.UseBlocked, match="record the day it was opened"):
        services.authorize_use(
            actor=analyst,
            context_type="quality.sample",
            context_id=1,
            activity="HPLC-ASSAY",
            test_code="assay",
            profile_ref="",
            equipment=[],
            reagents=[lot],
            reason="Assay run",
        )
    opened = open_lot(people, lot)
    finding = reagent_eligibility(fresh(lot))
    assert finding.ok
    assert finding.evidence["opened_on"] == opened.opened_on.isoformat()
    assert finding.evidence["last_use_on"] == opened.last_use_on.isoformat()
    uses = services.authorize_use(
        actor=analyst,
        context_type="quality.sample",
        context_id=1,
        activity="HPLC-ASSAY",
        test_code="assay",
        profile_ref="",
        equipment=[],
        reagents=[fresh(lot)],
        reason="Assay run",
    )
    assert uses[0].eligibility["last_use_on"] == opened.last_use_on.isoformat()
    # Judged on an earlier day, before the opening, the lot was not usable.
    assert not reagent_eligibility(fresh(lot), start_of(today() - timedelta(days=1))).ok


def test_the_opening_is_recorded_once_by_an_analyst_or_quality_with_its_audit(people):
    lot = make_reagent(people, "RG-OPEN", in_use_days=7)
    for who in ("reviewer", "auditor", "admin"):
        with pytest.raises(PermissionDenied):
            open_lot(people, lot, who=who)
    with pytest.raises(ValidationError, match="changed since"):
        services.open_reagent(
            actor=people["analyst"],
            reagent=lot,
            opened_on=today(),
            expected_revision=lot.revision - 1,
        )
    with pytest.raises(ValidationError, match="future"):
        open_lot(people, lot, today() + timedelta(days=1))
    with pytest.raises(ValidationError, match="was not opened before"):
        open_lot(people, lot, lot.received_on - timedelta(days=1))
    revision = fresh(lot).revision
    opened = services.open_reagent(
        actor=people["quality"],
        reagent=lot,
        opened_on=today() - timedelta(days=1),
        expected_revision=revision,
        note="Bottle 1 of 2",
    )
    assert opened.revision == revision + 1
    assert opened.opened_by == people["quality"] and opened.opened_at is not None
    event = AuditEvent.objects.get(action="reagent.opened", object_id=str(lot.pk))
    assert event.actor == people["quality"] and event.reason == "Bottle 1 of 2"
    assert event.before["opened_on"] is None
    assert event.after["opened_on"] == opened.opened_on.isoformat()
    assert event.before["last_use_on"] == lot.expiry_date.isoformat()
    assert event.after["last_use_on"] == opened.last_use_on.isoformat()
    with pytest.raises(ValidationError, match="already recorded"):
        open_lot(people, lot)
    assert AuditEvent.objects.filter(action="reagent.opened").count() == 1


def test_the_opening_is_not_after_the_lot_was_first_used(people):
    lot = make_reagent(people, "RG-USED")
    qualify_analyst(people, people["analyst"])
    analyst = people["analyst"]
    services.authorize_use(
        actor=analyst,
        context_type="quality.sample",
        context_id=3,
        activity="HPLC-ASSAY",
        test_code="assay",
        profile_ref="",
        equipment=[],
        reagents=[lot],
        reason="Assay run",
    )
    # Used today, so it was opened today at the latest; a later day cannot be recorded (and
    # a future day is refused anyway), but today or an earlier day can.
    first_use = timezone.localdate(lot.uses.get().used_at)
    with pytest.raises(ValidationError):
        open_lot(people, lot, first_use + timedelta(days=1))
    assert open_lot(people, lot, first_use).opened_on == first_use


def test_a_rejected_or_used_up_lot_is_not_opened(people):
    rejected = make_reagent(people, "RG-REJ", in_use_days=7)
    services.reject_reagent(actor=people["analyst"], reagent=rejected, reason="Contaminated")
    with pytest.raises(ValidationError, match="rejected lot"):
        open_lot(people, rejected)
    used = make_reagent(people, "RG-GONE", in_use_days=7)
    used = services.use_up_reagent(
        actor=people["analyst"], reagent=used, expected_revision=used.revision, reason="Empty"
    )
    with pytest.raises(ValidationError, match="used-up lot"):
        open_lot(people, used)


def test_release_is_refused_once_the_in_use_period_has_ended(people):
    lot = make_reagent(
        people,
        "RG-STALE",
        release=False,
        in_use_days=5,
        received_on=today() - timedelta(days=20),
    )
    open_lot(people, lot, today() - timedelta(days=10))
    with pytest.raises(ValidationError, match="expired"):
        services.release_reagent(
            actor=people["reviewer"],
            pin=PIN,
            reagent=lot,
            expected_revision=fresh(lot).revision,
            reason="Late",
        )


# --- Used up -----------------------------------------------------------------------------------


def test_a_used_up_lot_takes_no_further_use_and_stays_used_up(people):
    lot = make_reagent(people, "RG-LAST", kind="reference_standard")
    prep = make_reagent(
        people,
        "PREP-BEFORE",
        kind="prepared_solution",
        parent=lot,
        expiry_date=today() + timedelta(days=7),
    )
    for who in ("auditor", "admin"):
        with pytest.raises(PermissionDenied):
            services.use_up_reagent(
                actor=people[who], reagent=lot, expected_revision=lot.revision, reason="Empty"
            )
    with pytest.raises(ValidationError, match="State why"):
        services.use_up_reagent(
            actor=people["reviewer"], reagent=lot, expected_revision=lot.revision, reason=" "
        )
    with pytest.raises(ValidationError, match="changed since"):
        services.use_up_reagent(
            actor=people["reviewer"],
            reagent=lot,
            expected_revision=lot.revision - 1,
            reason="Empty",
        )
    used = services.use_up_reagent(
        actor=people["reviewer"], reagent=lot, expected_revision=lot.revision, reason="Empty"
    )
    assert used.used_up_by == people["reviewer"] and used.used_up_at is not None
    event = AuditEvent.objects.get(action="reagent.used_up", object_id=str(lot.pk))
    assert event.reason == "Empty" and event.before["used_up_at"] is None
    finding = reagent_eligibility(fresh(lot))
    assert not finding.ok and finding.reasons[0].startswith("Lot was recorded as used up on")
    assert reagent_status(fresh(lot), today()) == ("Used up", "neutral")
    # Solutions already prepared keep their own dates; no new one is prepared from it.
    assert reagent_eligibility(fresh(prep)).ok
    with pytest.raises(ValidationError, match="used up"):
        make_reagent(people, "PREP-AFTER", kind="prepared_solution", parent=lot)
    with pytest.raises(ValidationError, match="already recorded as used up"):
        services.use_up_reagent(
            actor=people["analyst"], reagent=used, expected_revision=used.revision, reason="Again"
        )
    # A used-up lot found defective is still rejected.
    with pytest.raises(ValidationError, match="A quality person rejects it with a signature"):
        services.reject_reagent(actor=people["quality"], reagent=used, reason="Defective")
    rejected = reject_used(people, used, reason="Defective")
    assert rejected.state == ReagentLot.State.REJECTED and rejected.used_up_at is not None
    assert reagent_status(rejected, today())[0] == "Rejected"


def test_only_a_released_lot_is_recorded_used_up(people):
    waiting = make_reagent(people, "RG-WAIT", release=False)
    with pytest.raises(ValidationError, match="Only a released lot"):
        services.use_up_reagent(
            actor=people["analyst"], reagent=waiting, expected_revision=1, reason="Spilled"
        )


# --- Status, lists and reminders ---------------------------------------------------------------


def test_the_lot_has_one_status_and_the_filters_agree(people):
    waiting = make_reagent(people, "RG-A", release=False)
    released = make_reagent(people, "RG-B", expiry_days=200)
    soon = make_reagent(people, "RG-C", in_use_days=5)
    open_lot(people, soon)
    ended = make_reagent(people, "RG-D", in_use_days=2, received_on=today() - timedelta(days=9))
    open_lot(people, ended, today() - timedelta(days=4))
    used = make_reagent(people, "RG-E")
    services.use_up_reagent(
        actor=people["analyst"], reagent=used, expected_revision=used.revision, reason="Empty"
    )
    rejected = make_reagent(people, "RG-F")
    services.reject_reagent(actor=people["analyst"], reagent=rejected, reason="Bad")
    expected = {
        waiting.pk: ("Awaiting release", "received"),
        released.pk: ("Released", "released"),
        soon.pk: ("Expiring soon", "expiring"),
        ended.pk: ("Expired", "expired"),
        used.pk: ("Used up", "used_up"),
        rejected.pk: ("Rejected", "rejected"),
    }
    lots = ReagentLot.objects.all()
    for lot in lots:
        assert reagent_status(lot, today())[0] == expected[lot.pk][0], lot.identifier
    for key in ("received", "released", "expiring", "expired", "used_up", "rejected"):
        found = set(reagent_filter(lots, key, today()).values_list("pk", flat=True))
        wanted = {pk for pk, (_, k) in expected.items() if k == key}
        if key == "released":
            wanted |= {soon.pk}  # expiring soon is still released
        assert found == wanted, key
    # Reminders follow the last day of use and leave out used-up lots.
    due = [r.label for r in reminders.reminders(today(), DUE_SOON_DAYS, kind="reagent")]
    assert any(label.startswith("RG-C") for label in due)
    assert not any(label.startswith(("RG-E", "RG-D")) for label in due)
    assert set(reminders.expired_reagents(today()).values_list("pk", flat=True)) == {ended.pk}
    # The bench never offers a used-up lot, and names one whose opening is not recorded.
    sealed = make_reagent(people, "RG-G", in_use_days=30)
    choices = dict(services.bench_choices()["reagents"])
    assert used.pk not in choices and rejected.pk not in choices
    assert choices[sealed.pk].endswith("Opening not recorded")
    assert choices[released.pk].endswith("Ready")


# --- Certificate files -------------------------------------------------------------------------


def test_a_certificate_file_is_kept_unchanged_and_advances_the_lot(people):
    lot = make_reagent(people, "RG-COA", release=False)
    with pytest.raises(PermissionDenied):
        reagent_files.attach_certificate(
            actor=people["reviewer"],
            reagent=lot,
            upload=upload(),
            description="CoA",
            expected_revision=lot.revision,
        )
    with pytest.raises(ValidationError, match="empty"):
        reagent_files.attach_certificate(
            actor=people["analyst"],
            reagent=lot,
            upload=upload(b""),
            description="CoA",
            expected_revision=lot.revision,
        )
    with pytest.raises(ValidationError, match="changed since"):
        reagent_files.attach_certificate(
            actor=people["analyst"],
            reagent=lot,
            upload=upload(),
            description="CoA",
            expected_revision=lot.revision + 1,
        )
    stored = reagent_files.attach_certificate(
        actor=people["analyst"],
        reagent=lot,
        upload=upload(name="../folder/coa\x07.pdf"),
        description=" Supplier CoA ",
        expected_revision=lot.revision,
    )
    assert stored.filename == "coa.pdf" and stored.description == "Supplier CoA"
    assert reagent_files.verified_content(stored) == b"Synthetic certificate of analysis"
    event = AuditEvent.objects.get(action="reagent.certificate_attached")
    assert event.after["sha256"] == stored.sha256 and event.object_id == str(lot.pk)
    with pytest.raises(ValidationError, match="already attached"):
        reagent_files.attach_certificate(
            actor=people["quality"],
            reagent=lot,
            upload=upload(name="again.pdf"),
            description="CoA",
            expected_revision=fresh(lot).revision,
        )
    # A release signed over the files as they were is stale once another file is attached.
    with pytest.raises(ValidationError):
        services.release_reagent(
            actor=people["reviewer"],
            pin=PIN,
            reagent=lot,
            expected_revision=lot.revision,
            reason="Certificate checked",
        )
    # A tampered copy fails its integrity check.
    stored.content = b"changed"
    with pytest.raises(ValidationError, match="integrity"):
        reagent_files.verified_content(stored)


def test_certificate_files_stop_at_the_limit_and_on_a_closed_lot(people, monkeypatch):
    monkeypatch.setattr(reagent_files, "MAX_FILES", 1)
    lot = make_reagent(people, "RG-MAX")
    reagent_files.attach_certificate(
        actor=people["analyst"],
        reagent=lot,
        upload=upload(b"one"),
        description="CoA",
        expected_revision=fresh(lot).revision,
    )
    with pytest.raises(ValidationError, match="at most 1"):
        reagent_files.attach_certificate(
            actor=people["analyst"],
            reagent=lot,
            upload=upload(b"two"),
            description="CoA",
            expected_revision=fresh(lot).revision,
        )
    services.reject_reagent(actor=people["analyst"], reagent=lot, reason="Bad")
    monkeypatch.setattr(reagent_files, "MAX_FILES", 10)
    with pytest.raises(ValidationError, match="rejected or used-up"):
        reagent_files.attach_certificate(
            actor=people["analyst"],
            reagent=lot,
            upload=upload(b"three"),
            description="CoA",
            expected_revision=fresh(lot).revision,
        )


# --- Database guards ---------------------------------------------------------------------------


def test_the_database_records_the_opening_and_used_up_once_and_keeps_identity(people):
    lot = make_reagent(people, "RG-DB", in_use_days=10)
    lot = open_lot(people, lot, today() - timedelta(days=1))
    rows = ReagentLot.objects.filter(pk=lot.pk)
    revision = lot.revision
    for change in (
        {"opened_on": today()},
        {"opened_at": timezone.now()},
        {"opened_by": people["quality"]},
        {"in_use_days": 20},
        {"expiry_date": lot.expiry_date + timedelta(days=1)},
        {"storage_condition": "Changed"},
        {"registered_supplier": None},
        {"released_at": timezone.now()},
        {"state": "received"},
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            rows.update(revision=revision + 1, **change)
    # Every change advances the revision.
    with pytest.raises(DatabaseError), transaction.atomic():
        rows.update(used_up_at=timezone.now(), used_up_by=people["analyst"])
    rows.update(used_up_at=timezone.now(), used_up_by=people["analyst"], revision=revision + 1)
    with pytest.raises(DatabaseError), transaction.atomic():
        rows.update(used_up_at=None, used_up_by=None, revision=revision + 2)
    with pytest.raises(DatabaseError), transaction.atomic():
        rows.update(used_up_at=timezone.now(), revision=revision + 2)
    with pytest.raises(DatabaseError), transaction.atomic():
        rows.delete()
    # A rejected lot is not opened; an unreleased one is not used up; the parts go together.
    rejected = make_reagent(people, "RG-DBREJ", in_use_days=10)
    services.reject_reagent(actor=people["analyst"], reagent=rejected, reason="Bad")
    rejected = fresh(rejected)
    with pytest.raises(DatabaseError), transaction.atomic():
        ReagentLot.objects.filter(pk=rejected.pk).update(
            opened_on=today(),
            opened_by=people["analyst"],
            opened_at=timezone.now(),
            revision=rejected.revision + 1,
        )
    waiting = make_reagent(people, "RG-DBWAIT", release=False)
    with pytest.raises(DatabaseError), transaction.atomic():
        ReagentLot.objects.filter(pk=waiting.pk).update(
            used_up_at=timezone.now(), used_up_by=people["analyst"], revision=2
        )
    with pytest.raises(IntegrityError), transaction.atomic():
        ReagentLot.objects.filter(pk=waiting.pk).update(opened_on=today(), revision=2)


def test_certificate_files_are_append_only(people):
    lot = make_reagent(people, "RG-DBCOA")
    stored = reagent_files.attach_certificate(
        actor=people["analyst"],
        reagent=lot,
        upload=upload(),
        description="CoA",
        expected_revision=lot.revision,
    )
    rows = ReagentCertificate.objects.filter(pk=stored.pk)
    for change in ({"content": b"changed"}, {"description": "Other"}, {"sha256": "0" * 64}):
        with pytest.raises(DatabaseError), transaction.atomic():
            rows.update(**change)
    with pytest.raises(DatabaseError), transaction.atomic():
        rows.delete()


# --- Independence, dates of a preparation, concurrency -----------------------------------------


def test_who_opened_the_lot_or_attached_its_certificate_does_not_release_it(people):
    # One person holding the analyst and reviewer roles.
    both = people["analyst2"]
    both.groups.add(people["reviewer"].groups.get())
    opened = make_reagent(people, "RG-OPENER", release=False, in_use_days=10)
    open_lot(people, opened, who="analyst2")
    with pytest.raises(PermissionDenied, match="recorded this lot's opening"):
        services.release_reagent(
            actor=both,
            pin=PIN,
            reagent=opened,
            expected_revision=fresh(opened).revision,
            reason="x",
        )
    filed = make_reagent(people, "RG-FILER", release=False)
    reagent_files.attach_certificate(
        actor=both,
        reagent=filed,
        upload=upload(),
        description="CoA",
        expected_revision=filed.revision,
    )
    with pytest.raises(PermissionDenied, match="attached a certificate file"):
        services.release_reagent(
            actor=both, pin=PIN, reagent=filed, expected_revision=fresh(filed).revision, reason="x"
        )
    assert services.release_refusal(fresh(filed), people["reviewer"]) == ""
    released = services.release_reagent(
        actor=people["reviewer"],
        pin=PIN,
        reagent=filed,
        expected_revision=fresh(filed).revision,
        reason="Independent review",
    )
    assert released.state == ReagentLot.State.RELEASED


def released_on(people, lot, day, monkeypatch):
    """Release ``lot`` as if signed at nine on ``day``."""
    moment = start_of(day) + timedelta(hours=9)
    with monkeypatch.context() as patch:
        patch.setattr(timezone, "now", lambda: moment)
        return release_lot(people, lot)


def test_a_solution_is_not_dated_before_its_lots_were_received_released_or_opened(
    people, monkeypatch
):
    source = make_reagent(
        people,
        "STD-DATES",
        kind="reference_standard",
        received_on=today() - timedelta(days=10),
        release=False,
    )
    released_on(people, source, today() - timedelta(days=8), monkeypatch)
    with pytest.raises(ValidationError, match="received or prepared later, on"):
        make_solution(people, "PREP-EARLY", parent=source, received_on=today() - timedelta(days=11))
    with pytest.raises(ValidationError, match="had not been released for use"):
        make_solution(
            people, "PREP-UNRELEASED", parent=source, received_on=today() - timedelta(days=9)
        )
    open_lot(people, source, today() - timedelta(days=4))
    with pytest.raises(ValidationError, match="opened on .*not prepared from it before"):
        make_solution(
            people, "PREP-BEFORE-OPEN", parent=source, received_on=today() - timedelta(days=5)
        )
    prep = make_solution(
        people,
        "PREP-ON-OPEN",
        parent=source,
        received_on=today() - timedelta(days=4),
        expiry_date=today() + timedelta(days=3),
    )
    assert prep.received_on == fresh(source).opened_on


def test_the_opening_is_not_dated_after_a_solution_was_prepared_from_the_lot(people, monkeypatch):
    source = make_reagent(
        people, "STD-PREP", received_on=today() - timedelta(days=10), release=False
    )
    released_on(people, source, today() - timedelta(days=8), monkeypatch)
    make_solution(
        people,
        "PREP-FIRST",
        parent=source,
        received_on=today() - timedelta(days=6),
        expiry_date=today() + timedelta(days=3),
    )
    with pytest.raises(ValidationError, match="first used on"):
        open_lot(people, source, today() - timedelta(days=5))
    assert open_lot(people, source, today() - timedelta(days=6)).opened_on == today() - timedelta(
        days=6
    )


def test_a_use_waiting_on_the_lot_is_refused_once_it_is_recorded_used_up(people, monkeypatch):
    lot = make_reagent(people, "RG-RACE")
    qualify_analyst(people, people["analyst"])
    outcome = run_interleaved(
        monkeypatch,
        services,
        "record_event",
        lambda: services.use_up_reagent(
            actor=people["reviewer"], reagent=lot, expected_revision=lot.revision, reason="Empty"
        ),
        lambda: services.authorize_use(
            actor=people["analyst"],
            context_type="quality.sample",
            context_id=9,
            activity="HPLC-ASSAY",
            reagents=[lot],
            reason="Assay run",
        ),
    )
    assert isinstance(outcome["first"], ReagentLot), outcome
    assert isinstance(outcome["second"], services.UseBlocked), outcome
    assert "used up" in str(outcome["second"])
    assert not fresh(lot).uses.exists()
