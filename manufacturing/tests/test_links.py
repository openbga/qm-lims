"""Atomicity, independence from lot disposition and immutable batch history."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connections, transaction

from core.models import AuditEvent, ElectronicSignature
from manufacturing import services
from manufacturing.models import Batch, Link
from quality.models import Lot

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
