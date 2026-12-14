"""Atomicity, independence from lot disposition and immutable batch history."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connections, transaction

from core.models import AuditEvent, ElectronicSignature
from manufacturing import services
from manufacturing.models import Batch, Link
from quality import rejection
from quality.models import Lot
from tests.test_lot_receipt import PIN

from .conftest import EVIDENCE, SOURCE

pytestmark = pytest.mark.django_db


def test_add_correct_and_withdraw_are_attributed_additions(people, batch, lots):
    actor = people["quality"]
    before = list(Lot.objects.values())
    original = batch.links.get()
    link = services.record_link(
        actor=actor, batch=batch, shipment="  SYN-DISPATCH-A  ", expected_revision=1, **EVIDENCE
    )
    corrected = services.revise_link(
        actor=people["receiver"],
        link=link,
        expected_revision=2,
        document="SYN-PACK-3",
        version="B",
        reason="Used the packing list",
    )
    withdrawn = services.revise_link(
        actor=actor, link=corrected, expected_revision=3, withdraw=True, reason="Wrong batch"
    )
    assert list(batch.links.all()) == [original, link, corrected, withdrawn]
    assert list(services.current()) == [original]
    assert corrected.shipment == withdrawn.shipment == "SYN-DISPATCH-A"
    assert corrected.reference == withdrawn.reference == "SYN-PACK-3 · B"
    assert corrected.replaces == link and withdrawn.replaces == corrected
    assert withdrawn.withdrawn
    events = AuditEvent.objects.filter(action__startswith="manufacturing.").order_by("occurred_at")
    assert list(events.values_list("action", flat=True)) == [
        "manufacturing.batch_recorded",
        "manufacturing.link_recorded",
        "manufacturing.link_recorded",
        "manufacturing.link_corrected",
        "manufacturing.link_withdrawn",
    ]
    assert (events[3].actor, events[3].reason) == (people["receiver"], "Used the packing list")
    assert (events[3].before["document"], events[3].after["document"]) == (
        "SYN-USE-1",
        "SYN-PACK-3",
    )
    assert events[4].before == events[3].after
    assert events[4].after["withdrawn"] and events[4].after["replaces"] == corrected.pk
    assert list(Lot.objects.values()) == before and not ElectronicSignature.objects.exists()


@pytest.mark.parametrize("role", ["admin", "analyst", "reviewer", "auditor", "inactive"])
def test_mutations_require_active_quality_role(people, lots, batch, role):
    if role == "inactive":
        actor = people["receiver"]
        type(actor).objects.filter(pk=actor.pk).update(is_active=False)
    else:
        actor = people[role]
    with pytest.raises(PermissionDenied):
        services.record_batch(actor=actor, system="Other", number="SYN", lot=lots[1], **EVIDENCE)
    with pytest.raises(PermissionDenied):
        services.record_link(actor=actor, batch=batch, lot=lots[1], expected_revision=1, **EVIDENCE)
    with pytest.raises(PermissionDenied):
        services.revise_link(
            actor=actor, link=batch.links.get(), expected_revision=1, withdraw=True, reason="Wrong"
        )
    assert Batch.objects.count() == Link.objects.count() == 1


@pytest.mark.parametrize(
    "bad",
    [
        {"system": "  "},
        {"number": "two\nlines"},
        {"number": "SYN\u202e123"},
        {"document": " "},
        {"version": "V" * 81},
        {"reason": " \t "},
        {"lot": None},
    ],
)
def test_invalid_first_record_leaves_no_batch_or_event(people, lots, bad):
    with pytest.raises(ValidationError):
        services.record_batch(
            actor=people["quality"], **(SOURCE | EVIDENCE | {"lot": lots[0]} | bad)
        )
    assert not Batch.objects.exists() and not Link.objects.exists()
    assert not AuditEvent.objects.filter(action__startswith="manufacturing.").exists()


def test_rechecks_lot_and_refuses_missing_or_conflicting_identity(people, lots, batch):
    actor = people["quality"]
    cancelled = Lot.objects.create(
        number="SYN-CANCELLED",
        material="Synthetic",
        rules=lots[0].rules,
        created_by=actor,
        state="cancelled",
        disposition_evidence={"decision": {}, "schema": ""},
    )
    cancelled.state = "released"  # It is the locked database record that counts.
    with pytest.raises(ValidationError, match="already has that batch"):
        services.record_batch(actor=actor, lot=lots[1], **SOURCE, **EVIDENCE)
    for bad in (
        {"lot": cancelled},
        {"lot": lots[0]},
        {"lot": lots[1], "shipment": "Both"},
        {"shipment": " "},
        {"shipment": "SY\u200bN"},
        {},
    ):
        with pytest.raises(ValidationError):
            services.record_link(actor=actor, batch=batch, expected_revision=1, **bad, **EVIDENCE)
    with pytest.raises(ValidationError, match="have not changed"):
        services.revise_link(actor=actor, link=batch.links.get(), expected_revision=1, **EVIDENCE)
    assert batch.links.count() == 1


def test_other_side_change_and_replaced_link_are_stale(people, lots, batch):
    actor = people["quality"]
    first = batch.links.get()
    services.record_link(actor=actor, batch=batch, lot=lots[1], expected_revision=1, **EVIDENCE)
    with pytest.raises(ValidationError, match="links changed"):
        services.record_link(
            actor=actor, batch=batch, shipment="SYN-S", expected_revision=1, **EVIDENCE
        )
    services.revise_link(
        actor=actor, link=first, withdraw=True, reason="Wrong", expected_revision=2
    )
    with pytest.raises(ValidationError, match="links changed"):
        services.revise_link(
            actor=actor, link=first, expected_revision=3, **(EVIDENCE | {"version": "B"})
        )
    assert batch.links.count() == 3 and services.current().get().lot == lots[1]


def test_no_change_if_audit_fails(monkeypatch, people, lots, batch):
    def refuse(**kwargs):
        raise RuntimeError("Synthetic failed audit")

    monkeypatch.setattr(services, "record_event", refuse)
    with pytest.raises(RuntimeError, match="failed audit"):
        services.record_link(
            actor=people["quality"], batch=batch, lot=lots[1], expected_revision=1, **EVIDENCE
        )
    assert batch.links.count() == 1


def test_database_guards_block_duplicate_and_rewritten_evidence(people, batch, lots):
    first = batch.links.get()
    for rows in (Batch.objects.all(), Link.objects.all()):
        with pytest.raises(DatabaseError), transaction.atomic():
            rows.update(recorded_by=people["admin"])
    with pytest.raises(DatabaseError), transaction.atomic():
        Link.objects.all().delete()
    other = services.record_batch(
        actor=people["quality"], lot=lots[0], system="Other", number=SOURCE["number"], **EVIDENCE
    )
    for changes in (
        {},
        {"shipment": "Both"},
        {"lot": None},
        {"lot": lots[1], "revision": 3},
        {"replaces": first, "lot": lots[1], "version": "B"},
        {"replaces": first, "version": "B", "batch": other},
        {"replaces": first, "version": "B", "withdrawn": True},
        {"replaces": first},
        {"withdrawn": True, "lot": lots[1]},
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            Link.objects.create(
                **(
                    {
                        "recorded_by": people["quality"],
                        "revision": 2,
                        "batch": batch,
                        "lot": lots[0],
                    }
                    | EVIDENCE
                    | changes
                )
            )
    assert list(batch.links.all()) == [first]


@pytest.mark.django_db(transaction=True)
def test_opposite_sides_cannot_advance_the_same_batch_revision(people, lots, batch):
    start = Barrier(2, timeout=10)

    def record(actor, **fields):
        try:
            start.wait()
            services.record_link(
                actor=actor, batch=batch, expected_revision=1, **fields, **EVIDENCE
            )
            return "recorded"
        except ValidationError as exc:
            assert exc.messages == [services.STALE]
            return "stale"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as workers:
        material = workers.submit(record, people["quality"], lot=lots[1])
        shipment = workers.submit(record, people["receiver"], shipment="SYN-DEST")
        assert sorted([material.result(timeout=15), shipment.result(timeout=15)]) == [
            "recorded",
            "stale",
        ]
    assert list(batch.links.values_list("revision", flat=True)) == [1, 2]
    assert AuditEvent.objects.filter(action="manufacturing.link_recorded").count() == 2


def test_relink_only_after_withdrawal_keeps_the_previous_chain(people, batch):
    actor = people["quality"]

    def add(revision):
        return services.record_link(
            actor=actor, batch=batch, shipment="SYN-OUT", expected_revision=revision, **EVIDENCE
        )

    first = add(1)
    corrected = services.revise_link(
        actor=actor, link=first, expected_revision=2, **(EVIDENCE | {"version": "B"})
    )
    with pytest.raises(ValidationError, match="already has the link"):
        add(3)
    withdrawal = services.revise_link(
        actor=actor, link=corrected, expected_revision=3, withdraw=True, reason="Wrong batch"
    )
    with pytest.raises(ValidationError, match="links changed"):
        services.revise_link(
            actor=actor, link=withdrawal, expected_revision=4, **(EVIDENCE | {"version": "C"})
        )
    latest = add(4)
    assert list(services.current().filter(shipment="SYN-OUT")) == [latest]
    assert list(batch.links.filter(shipment="SYN-OUT")) == [first, corrected, withdrawal, latest]
    assert latest.replaces_id is None


@pytest.mark.django_db(transaction=True)
def test_concurrent_first_links_cannot_silently_share_a_batch(people, lots):
    start = Barrier(2, timeout=10)

    def register(actor, lot):
        try:
            start.wait()
            services.record_batch(actor=actor, lot=lot, **SOURCE, **EVIDENCE)
            return "recorded"
        except ValidationError as exc:
            assert "already has that batch" in str(exc)
            return "duplicate"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(register, people["quality"], lots[0])
        second = workers.submit(register, people["receiver"], lots[1])
        assert sorted([first.result(timeout=15), second.result(timeout=15)]) == [
            "duplicate",
            "recorded",
        ]
    assert Batch.objects.count() == Link.objects.count() == 1
    batch = Batch.objects.get()
    assert batch.recorded_by == batch.links.get().recorded_by
    assert AuditEvent.objects.filter(action__startswith="manufacturing.").count() == 2


def cancel(people, lot, basis):
    return rejection.cancel_receipt(
        actor=people["quality"],
        pin=PIN,
        lot=lot,
        expected_revision=lot.revision,
        reason="Synthetic duplicate receipt",
        basis=basis,
    )


@pytest.mark.django_db(transaction=True)
def test_material_use_blocks_even_an_already_open_cancellation(people, lots, batch):
    lot = lots[1]
    actor = people["receiver"]
    preview = rejection.cancellation_preview(lot)
    assert preview.possible
    use = services.record_link(actor=actor, batch=batch, lot=lot, expected_revision=1, **EVIDENCE)
    shipment = services.record_link(
        actor=actor, batch=batch, shipment="SYN-OUT", expected_revision=2, **EVIDENCE
    )
    with pytest.raises(ValidationError, match=batch.number):
        cancel(people, lot, preview.basis)
    lot.refresh_from_db()
    assert lot.state == "quarantine" and not lot.disposition_evidence
    assert not AuditEvent.objects.filter(action="signed.cancelled").exists()
    assert not ElectronicSignature.objects.filter(meaning="cancelled").exists()
    assert rejection.rejection_preview(lot).possible
    assert services.current().filter(pk__in=[use.pk, shipment.pk]).count() == 2


@pytest.mark.django_db(transaction=True)
def test_only_current_material_links_prevent_cancellation_and_history_survives(people, lots):
    actor, lot = people["receiver"], lots[0]
    first = services.record_batch(actor=actor, lot=lot, **SOURCE, **EVIDENCE)
    other = services.record_batch(
        actor=actor, lot=lot, system="SYN-Other", number=first.number, **EVIDENCE
    )
    initial = first.links.get()
    changed = services.revise_link(
        actor=actor, link=initial, expected_revision=1, **(EVIDENCE | {"version": "B"})
    )
    reasons = rejection.cancellation_refusals(lot)
    assert sum(str(first) in reason for reason in reasons) == 1
    assert sum(str(other) in reason for reason in reasons) == 1
    shipment = services.record_link(
        actor=actor, batch=first, shipment="SYN-OUT", expected_revision=2, **EVIDENCE
    )
    withdrawal = services.revise_link(
        actor=actor, link=changed, expected_revision=3, withdraw=True, reason="Mistaken link"
    )
    remaining = rejection.cancellation_preview(lot)
    assert not remaining.possible
    assert str(first) not in " ".join(remaining.reasons)
    with pytest.raises(ValidationError, match=other.system):
        cancel(people, lot, remaining.basis)
    services.revise_link(
        actor=actor, link=other.links.get(), expected_revision=1, withdraw=True, reason="Duplicate"
    )
    preview = rejection.cancellation_preview(lot)
    assert preview.possible
    history = list(Link.objects.order_by("pk").values())
    cancelled = cancel(people, lot, preview.basis)
    assert cancelled.state == "cancelled"
    assert cancelled.disposition_evidence == {**preview.evidence, "reference": ""}
    assert list(Link.objects.order_by("pk").values()) == history
    assert list(first.links.all()) == [initial, changed, shipment, withdrawal]
    assert list(services.current()) == [shipment]
    assert AuditEvent.objects.filter(action="manufacturing.link_withdrawn").count() == 2
    with pytest.raises(ValidationError, match="cancelled"):
        services.record_link(actor=actor, batch=first, lot=lot, expected_revision=4, **EVIDENCE)


@pytest.mark.django_db(transaction=True)
def test_material_use_and_cancellation_cannot_both_commit(people, lots, batch):
    lot = lots[1]
    basis = rejection.cancellation_preview(lot).basis
    start = Barrier(2, timeout=10)

    def attempt(action):
        try:
            start.wait()
            if action == "cancel":
                cancel(people, lot, basis)
            else:
                services.record_link(
                    actor=people["receiver"], batch=batch, lot=lot, expected_revision=1, **EVIDENCE
                )
            return True
        except ValidationError as error:
            assert (batch.number if action == "cancel" else "cancelled") in str(error)
            return False
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        cancelled, used = pool.map(attempt, ("cancel", "use"))
    assert cancelled != used
    lot.refresh_from_db()
    assert lot.state == ("cancelled" if cancelled else "quarantine")
    assert ElectronicSignature.objects.filter(meaning="cancelled").exists() == cancelled
    assert AuditEvent.objects.filter(action="signed.cancelled").exists() == cancelled
    assert services.current().filter(lot=lot, batch=batch).exists() == used
