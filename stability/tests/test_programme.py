"""Yearly enrolment, authority, current production facts and database history guards."""

from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.urls import reverse
from django.utils import timezone

from accounts import services as accounts
from catalog import services as catalog
from core.models import AuditEvent, ElectronicSignature, PINCredential
from laboratory.tests.helpers import run_interleaved
from quality import rejection
from sampling import services as sampling
from stability import enrolment, services
from stability.models import NoProduction, ProductionFacts, Protocol, Pull, Study
from stability.programme import programme

from .helpers import PIN, approved_protocol, draft_protocol, lot_of, make_lot, shelf_life

pytestmark = pytest.mark.django_db(transaction=True)
BOTTLE = {"type": "Bottle", "batches": 1}
BLISTER = {"type": "Blister", "batches": 2}


@pytest.fixture
def material(people):
    return catalog.create_material(
        actor=people["quality"],
        code="syn-programme",
        name="Synthetic powder",
        kind="finished_product",
        reason="Synthetic master data",
    )


def approve(people, material, *, lines=None, code="SYN-YEAR", year=None):
    options = dict(
        code=code,
        intervals=(30,),
        material=material,
        annual_batches=lines if lines is not None else [BOTTLE, BLISTER],
    )
    if year is None:
        return approved_protocol(people, **options)
    with patch("django.utils.timezone.now", return_value=datetime(year, 7, 1, 12, tzinfo=UTC)):
        return approved_protocol(people, **options)


def place(people, protocol, lot, **overrides):
    return enrolment.record_production(
        **{
            "actor": people["quality"],
            "protocol": protocol,
            "lot": lot,
            "year": timezone.localdate().year,
            "expected_id": None,
            "expected_revision": lot.revision,
            "packaging": ["Bottle"],
            "basis": "SYN-BATCH-01",
            "reason": "Checked production record",
            **overrides,
        }
    )


def start(people, protocol, lot, identifier="SYN-STUDY", **overrides):
    return services.start_study(
        **{
            "actor": people["analyst"],
            "protocol": protocol,
            "lot": lot,
            "identifier": identifier,
            "container_closure": "Synthetic closure",
            "start_date": timezone.localdate(),
            "packaging": "Bottle",
            "reason": "Synthetic study",
            **overrides,
        }
    )


def test_approval_covers_the_material_and_every_count_and_binds_the_author(people, material):
    for lines in (
        [],
        [BOTTLE, BOTTLE],
        [BOTTLE, {"type": "bottle", "batches": 2}],
        [{"type": "Box", "batches": 0}],
        [{"type": "Box", "batches": True}],
        [{"type": "Box"}],
        [{"type": " ", "batches": 2}],
    ):
        with pytest.raises(ValidationError):
            approve(people, material, lines=lines)
    with pytest.raises(ValidationError, match="material"):
        approve(people, None)
    config = shelf_life(people)
    with pytest.raises(ValidationError, match="same material"):
        draft_protocol(
            people,
            material=material,
            annual_batches=[BOTTLE],
            specification=config["specification"],
        )
    draft = draft_protocol(people, material=material, annual_batches=[BOTTLE, BLISTER])
    people["analyst"].groups.add(people["quality"].groups.get())
    args = dict(pin=PIN, protocol=draft, expected_revision=draft.revision, reason="Checked")
    with pytest.raises(PermissionDenied, match="author"):
        services.approve_protocol(actor=people["analyst"], **args)
    with pytest.raises(ValidationError, match="Record changed"):
        services.approve_protocol(actor=people["quality"], **{**args, "expected_revision": 1})
    with pytest.raises(ValidationError, match="PIN was not accepted"):
        services.approve_protocol(actor=people["quality"], **{**args, "pin": "invalid"})
    draft.refresh_from_db()
    assert draft.state == "draft" and not programme().lines
    assert not ElectronicSignature.objects.filter(object_type="stability.protocol").exists()
    assert PINCredential.objects.get(user=people["quality"]).failures == 1
    assert AuditEvent.objects.filter(action="signature.denied", actor=people["quality"]).exists()
    version = services.approve_protocol(actor=people["quality"], **args)
    signature = ElectronicSignature.objects.get(object_type="stability.protocol")
    assert signature.content["annual_batches"] == [BOTTLE, BLISTER]
    assert signature.content["material"] == material.pk
    assert signature.content["content_digest"] == services.protocol_digest(version)
    assert signature.signed_at == version.approved_at
    with pytest.raises(DatabaseError), transaction.atomic():
        Protocol.objects.filter(pk=version.pk).update(annual_batches=[BOTTLE])


def test_unplaced_lot_is_never_dated_by_receipt_and_repeated_starts_count_once(people, material):
    protocol = approve(people, material)
    lot = make_lot(people)  # Only one catalog match to the received material.
    lines = programme().lines
    assert [line.status for line in lines] == ["No eligible lots recorded"] * 2
    assert lines[0].unplaced == [lot] and not lines[0].candidates
    for packaging in ("", "Box"):
        with pytest.raises(ValidationError, match="approved"):
            start(people, protocol, lot, packaging=packaging)
    for role in ("analyst", "reviewer", "admin", "auditor"):
        with pytest.raises(PermissionDenied):
            place(people, protocol, lot, actor=people[role])
    first = start(people, protocol, lot)
    assert programme().outside[0].study == first
    assert not programme().lines[0].total
    facts = place(people, protocol, lot)
    blister_lot = lot_of(people, material, "SYN-BLISTER")
    place(people, protocol, blister_lot, packaging=["Blister"])
    duplicate = start(people, protocol, lot, "SYN-SECOND")
    wrong = start(people, protocol, lot, "SYN-WRONG-PACK", packaging="Blister")
    extra = start(people, protocol, lot, "SYN-EXTRA", additional_reason="deviation")
    bottle, blister = programme().lines
    assert bottle.status == "Complete" and bottle.total == 1
    assert bottle.candidates == [(lot, facts)] and not bottle.unplaced
    assert [row.study for row in bottle.studies] == [first, duplicate, extra]
    assert bottle.studies[1].issue == "Lot already counted"
    assert "Significant deviation" in bottle.studies[2].explanation
    assert blister.status == "Due" and blister.total == 0
    assert [candidate for candidate, _ in blister.candidates] == [blister_lot]
    assert blister.outstanding == 2 and blister.studies[0].study == wrong
    assert "do not list" in blister.note
    newer = approve(people, material)
    start(people, newer, lot, "SYN-NEW-VERSION")
    bottle, blister = programme().lines
    assert bottle.protocol == newer and bottle.total == 1
    assert bottle.studies[-1].issue == "Lot already counted"
    assert blister.protocol == newer and blister.total == 0
    with pytest.raises(ValidationError, match="current approved"):
        start(people, protocol, lot, "SYN-STALE")


def test_versions_resolve_at_local_year_end_and_never_retrofit_earlier_years(people, material):
    lot = lot_of(people, material)
    with timezone.override(ZoneInfo("America/New_York")):
        year = timezone.localdate().year
        boundary = datetime(year - 1, 1, 1, 3, 30, tzinfo=UTC)
        with patch("django.utils.timezone.now", return_value=boundary):
            first = approve(people, material, lines=[BOTTLE])
        place(people, first, lot, year=year - 2)
        study = start(people, first, lot, start_date=date(year - 1, 1, 2))
        assert study.pulls.get().due_date == date(year - 1, 2, 1)
        approve(people, material, year=year - 1, lines=[{"type": "Bottle", "batches": 4}])
        final = approve(people, material, year=year - 1, lines=[{"type": "Bottle", "batches": 3}])
        current = approve(people, material, lines=[BLISTER])
        lines = programme().lines
        assert [(row.year, row.protocol, row.required) for row in lines] == [
            (year, current, 2),
            (year - 1, final, 3),
            (year - 2, first, 1),
        ]
        assert lines[-1].total == 1 and lines[-1].studies[0].late
        assert lines[-1].current_packaging == ""
        assert lines[1].status == "No eligible lots recorded"
        newer = lot_of(people, material, "SYN-LATER")
        place(people, current, newer, year=year - 1)
        assert programme().lines[1].status == "Overdue"


def test_corrections_reattribute_the_same_study_with_a_reason_and_history(people, material):
    year = timezone.localdate().year
    protocol = approve(people, material, year=year - 1)
    lot = lot_of(people, material)
    first = place(people, protocol, lot, year=year - 1)
    study = start(people, protocol, lot)
    assert programme().lines[2].total == 1
    correction = place(
        people,
        protocol,
        lot,
        expected_id=first.pk,
        year=None,
        manufactured_on=timezone.localdate(),
        packaging=["Bottle", "Blister"],
        reason="Transcription error",
        basis="SYN-BATCH-02",
    )
    assert correction.corrects == first
    assert [line.total for line in programme().lines] == [1, 0, 0, 0]
    assert not programme().lines[0].studies[0].late
    audit = AuditEvent.objects.get(action="stability.production_corrected")
    assert audit.actor == people["quality"] and audit.reason == correction.reason
    assert audit.before["year"] == year - 1 and audit.after["corrects"] == first.pk
    with pytest.raises(ValidationError, match="changed"):
        place(people, protocol, lot, expected_id=first.pk)
    with pytest.raises(DatabaseError), transaction.atomic():
        ProductionFacts.objects.filter(pk=first.pk).update(year=year)
    with pytest.raises(DatabaseError), transaction.atomic():
        ProductionFacts.objects.filter(pk=correction.pk).delete()
    with pytest.raises(DatabaseError), transaction.atomic():
        Study.objects.filter(pk=study.pk).update(packaging="Blister")
    with pytest.raises(DatabaseError), transaction.atomic():
        Study.objects.create(
            protocol=protocol,
            lot=lot,
            identifier="SYN-BAD",
            packaging="Box",
            start_date=timezone.localdate(),
            container_closure="Synthetic",
            created_by=people["analyst"],
        )
    another = make_lot(people, "SYN-OTHER")
    with pytest.raises(DatabaseError), transaction.atomic():
        ProductionFacts.objects.create(
            lot=another,
            material=material,
            year=year,
            packaging=["Bottle"],
            basis="SYN",
            recorded_by=people["quality"],
            corrects=correction,
            reason="Unrelated",
        )


def test_no_production_is_explicit_and_never_overrides_later_production(people, material):
    protocol = approve(people, material)
    lot = make_lot(people)
    args = dict(
        protocol=protocol,
        packaging="Bottle",
        year=timezone.localdate().year,
        reason="Synthetic register",
    )
    with pytest.raises(PermissionDenied):
        enrolment.confirm_none(actor=people["analyst"], **args)
    with pytest.raises(ValidationError):
        enrolment.confirm_none(actor=people["quality"], **{**args, "year": args["year"] - 1})
    statement = enrolment.confirm_none(actor=people["quality"], **args)
    row = programme().lines[0]
    assert row.status == "No production confirmed" and row.unplaced == [lot]
    assert row.confirmation.reason == args["reason"] and not row.outstanding
    assert programme().lines[1].confirmation is None
    event = AuditEvent.objects.get(action="stability.no_production_confirmed")
    assert event.reason == statement.reason and event.actor_id == statement.recorded_by_id
    with pytest.raises(ValidationError, match="already"):
        enrolment.confirm_none(actor=people["quality"], **args)
    with pytest.raises(DatabaseError), transaction.atomic():
        NoProduction.objects.filter(pk=statement.pk).delete()
    place(people, protocol, lot)
    assert programme().lines[0].status == "Due"
    assert not programme().lines[0].confirmation
    with pytest.raises(ValidationError, match="recorded"):
        enrolment.confirm_none(actor=people["quality"], **args)
    facts = ProductionFacts.objects.get(lot=lot)
    place(people, protocol, lot, expected_id=facts.pk, packaging=["Blister"])
    assert programme().lines[0].status == "No eligible lots recorded"
    assert statement.pk != enrolment.confirm_none(actor=people["quality"], **args).pk


def test_year_and_packaging_must_be_supported_even_outside_an_annual_line(people, material):
    legacy = approved_protocol(people, code="SYN-OTHER")
    lot = make_lot(people)
    assert not programme().lines
    with pytest.raises(ValidationError, match="ongoing"):
        start(people, legacy, lot)
    previous = approve(people, material, lines=[BOTTLE])
    current = approve(people, material, lines=[BLISTER])
    today = timezone.localdate()
    for change in (
        {"packaging": []},
        {"packaging": ["Box"]},
        {"packaging": ["Blister", "Blister"]},
        {"year": None},
        {"year": today.year + 1},
        {"manufactured_on": today + timedelta(days=1)},
        {"manufactured_on": today, "year": today.year - 1},
        {"basis": "  "},
        {"reason": "  "},
        {"expected_revision": lot.revision - 1},
    ):
        with pytest.raises(ValidationError):
            place(people, current, lot, **change)
    assert not ProductionFacts.objects.exists()
    assert enrolment.packaging_types(material.pk) == ["Blister", "Bottle"]
    facts = place(people, previous, lot, year=today.year - 1)
    assert facts.year == today.year - 1
    assert [(line.year, line.packaging, line.scenario) for line in programme().lines] == [
        (today.year, "Blister", False),
    ]
    assert not programme().lines[0].eligible
    assert not AuditEvent.objects.filter(action="demo.stability_year").exists()


@pytest.mark.parametrize("rejected", [True, False])
def test_a_rejected_or_cancelled_lot_can_have_facts_but_never_counts(people, material, rejected):
    protocol = approve(people, material)
    lot = make_lot(people)
    action = rejection.reject_lot if rejected else rejection.cancel_receipt
    preview = rejection.rejection_preview if rejected else rejection.cancellation_preview
    signed = action(
        actor=people["quality"],
        pin=PIN,
        lot=lot,
        expected_revision=lot.revision,
        basis=preview(lot).basis,
        reason="Unusable or duplicate receipt",
        **({"grounds": "results"} if rejected else {}),
    )
    assert not programme().lines[0].unplaced
    place(people, protocol, signed)
    line = programme().lines[0]
    assert not line.unplaced and not line.candidates
    assert line.status == "No eligible lots recorded" and line.has_facts
    with pytest.raises(ValidationError, match="Production is recorded"):
        enrolment.confirm_none(
            actor=people["quality"],
            protocol=protocol,
            year=line.year,
            packaging=line.packaging,
            reason="Contradicts batch register",
        )


def test_ambiguous_names_and_reassignment_never_transfer_manufacture_or_studies(
    people, material, client
):
    first = approve(people, material)
    other = catalog.create_material(
        actor=people["quality"],
        code="syn-other",
        name=material.name,
        kind="finished_product",
        reason="Another synthetic material with the same name",
    )
    second = approve(people, other, code="SYN-SECOND")
    lot = make_lot(people)
    assert not enrolment.on_lot(lot)["protocol"]
    with pytest.raises(ValidationError, match="eligible"):
        place(people, first, lot)

    def assign(material):
        sampling.assign_requirements(
            actor=people["analyst"],
            lot=lot,
            material=material,
            stage="incoming",
            reason="Check the catalog code",
        )
        lot.refresh_from_db()

    assign(material)
    original = place(people, first, lot)
    start(people, first, lot)
    assert programme(material_id=material.pk).lines[0].total == 1
    previous_revision = lot.revision
    assign(other)
    assert enrolment.on_lot(lot)["mismatch"]
    client.force_login(people["quality"])
    response = client.get(reverse("quality:lot_detail", args=[lot.pk]))
    assert "Material changed" in response.content.decode()
    response = client.get(reverse("stability:production", args=[lot.pk]))
    assert response.context["form"].initial == {
        "expected_revision": lot.revision,
        "expected_id": original.pk,
    }
    displaced = programme(material_id=material.pk).lines[0]
    assert not displaced.total and "no longer eligible" in displaced.note
    unplaced = programme(material_id=other.pk).lines[0]
    assert unplaced.unplaced == [lot] and unplaced.unplaced[0].programme_conflict
    with pytest.raises(ValidationError, match="lot changed"):
        place(people, second, lot, expected_revision=previous_revision, expected_id=original.pk)
    correction = place(people, second, lot, expected_id=original.pk)
    assert correction.corrects == original and correction.material == other
    assert not programme(material_id=other.pk).lines[0].total
    result = programme(material_id=material.pk)
    assert not result.lines[0].total
    assert result.outside[0].facts is None and "different material" in result.outside[0].issue


def test_same_year_material_switch_retains_the_prior_study_without_applying_the_new_rule(
    people, material
):
    first = approve(people, material)
    old_lot = lot_of(people, material)
    place(people, first, old_lot)
    study = start(people, first, old_lot)
    other = catalog.create_material(
        actor=people["quality"],
        code="syn-replacement",
        name="Synthetic replacement",
        kind="finished_product",
        reason="Different catalog product",
    )
    approve(people, other)
    earlier = programme(code=first.code, material_id=material.pk)
    assert earlier.lines == []
    assert earlier.outside[0].study == study
    assert "No yearly rule" in earlier.outside[0].issue
    current = programme(material_id=other.pk)
    assert not current.outside
    assert all(not row.studies and not row.total for row in current.lines)


def test_quality_role_rechecked_after_waiting_for_the_account(people, material, monkeypatch):
    protocol = approve(people, material)
    lot = lot_of(people, material)
    lock_account = enrolment.lock_account

    def drop_authority(actor):
        lock_account(actor)
        actor.groups.clear()

    monkeypatch.setattr(enrolment, "lock_account", drop_authority)
    with pytest.raises(PermissionDenied, match="role"):
        place(people, protocol, lot)
    assert not ProductionFacts.objects.exists()


@pytest.mark.parametrize("action", ["draft", "start"])
def test_yearly_author_rechecked_after_waiting_for_role_change(
    people, material, monkeypatch, action
):
    actor = people["analyst"]
    protocol = approve(people, material, lines=[BOTTLE])
    lot = lot_of(people, material)
    place(people, protocol, lot)

    def write():
        if action == "start":
            return start(people, protocol, lot)
        return services.create_protocol(
            actor=actor,
            code=protocol.code,
            title=protocol.title,
            product=protocol.product,
            document_ref="SYN-PROTOCOL r2",
            test_profile_ref=protocol.test_profile_ref,
            material=material,
            annual_batches=[BLISTER],
            basis="Synthetic replacement rule",
            reason="New packaging",
        )

    results = run_interleaved(
        monkeypatch,
        accounts,
        "record_event",
        lambda: accounts.assign_roles(
            actor=people["admin"], user=actor, roles=["auditor"], reason="Synthetic role change"
        ),
        write,
    )
    assert results["first"] == actor
    assert isinstance(results["second"], PermissionDenied), results
    assert Protocol.objects.get(code=protocol.code) == protocol
    assert not Study.objects.exists() and not Pull.objects.exists()
    assert programme(code=protocol.code).lines[0].status == "Due"
    assert AuditEvent.objects.filter(action__in=["protocol.created", "study.started"]).count() == 1


def test_concurrent_corrections_recheck_the_origin_after_the_lock(people, material, monkeypatch):
    protocol = approve(people, material)
    lot = make_lot(people)
    first = place(people, protocol, lot)
    results = run_interleaved(
        monkeypatch,
        enrolment,
        "record_event",
        lambda: place(people, protocol, lot, expected_id=first.pk, basis="SYN-2"),
        lambda: place(
            people, protocol, lot, expected_id=first.pk, basis="SYN-3", actor=people["quality2"]
        ),
    )
    assert results["first"].corrects_id == first.pk
    assert isinstance(results["second"], ValidationError)
    assert ProductionFacts.objects.count() == 2


def test_production_blocks_a_concurrent_confirmation_under_a_different_code(
    people, material, monkeypatch
):
    first = approve(people, material)
    other = approve(people, material, code="SYN-ALSO")
    lot = make_lot(people)
    results = run_interleaved(
        monkeypatch,
        enrolment,
        "record_event",
        lambda: place(people, first, lot),
        lambda: enrolment.confirm_none(
            actor=people["quality2"],
            protocol=other,
            year=timezone.localdate().year,
            packaging="Bottle",
            reason="A stale report from the other programme",
        ),
    )
    assert isinstance(results["first"], ProductionFacts)
    assert isinstance(results["second"], ValidationError)
    assert "Production is recorded" in str(results["second"])
    assert not NoProduction.objects.exists()
    assert sum(row.status == "Due" for row in programme().lines) == 2


@pytest.mark.parametrize(
    ("model", "name"),
    [
        (ProductionFacts, "stability_production_stated"),
        (NoProduction, "stability_no_production_stated"),
    ],
)
def test_year_constraints_survive_restore_and_preserve_both_endpoints(model, name):
    """Reapply the exported check as pg_restore does, then test it independently of triggers."""
    from django.db import IntegrityError, connection

    with connection.cursor() as cursor:
        table = model._meta.db_table
        cursor.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conrelid = %s::regclass AND conname = %s",
            [table, name],
        )
        (definition,) = cursor.fetchone()
        with transaction.atomic():
            # Use the actual column types, including varchar casts in the expression.
            cursor.execute(
                "CREATE TEMP TABLE year_copy ON COMMIT DROP AS "
                f"SELECT * FROM {connection.ops.quote_name(table)} WITH NO DATA"
            )
            cursor.execute("ALTER TABLE year_copy ADD CONSTRAINT stated " + definition)
            cursor.execute(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conrelid = 'year_copy'::regclass AND conname = 'stated'"
            )
            assert cursor.fetchone() == (definition,)

            def insert(year, manufactured=None):
                if model is ProductionFacts:
                    cursor.execute(
                        "INSERT INTO year_copy (year, manufactured_on, packaging, basis, reason) "
                        "VALUES (%s, %s, %s, 'Synthetic facts', 'Checked')",
                        [year, manufactured, '["Synthetic"]'],
                    )
                else:
                    cursor.execute(
                        "INSERT INTO year_copy (year, packaging, reason) "
                        "VALUES (%s, 'Synthetic', 'Checked')",
                        [year],
                    )

            for year in (1, 9999):
                insert(year, date(year, 1, 1))
            for year in (0, 10000):
                with pytest.raises(IntegrityError), transaction.atomic():
                    insert(year)
            if model is ProductionFacts:
                with pytest.raises(IntegrityError), transaction.atomic():
                    insert(2026, date(2025, 12, 31))
