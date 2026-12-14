"""Inspection selections serialize on a lot and across lots in the same series."""

import pytest
from django.core.exceptions import ValidationError

from catalog.models import InspectionDecision
from core.models import AuditEvent, ElectronicSignature
from laboratory.tests.helpers import run_interleaved
from quality.models import Lot
from quality.services import current_receipt
from sampling import inspections
from sampling.services import current_assignment
from tests.test_lot_inspections import choose, receive
from tests.test_lot_inspections import world as world  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("collision", ["same receipt", "first in series", "next in series"])
def test_competing_choices_recheck_the_lot_or_the_series_before_inserting(
    world, monkeypatch, collision
):
    prior = None
    if collision == "next in series":
        choose(world, receive(world, number="SYN-PREVIOUS"))
        prior = InspectionDecision.objects.get()
    first = receive(world, number="SYN-FIRST")
    same = collision == "same receipt"
    other = Lot.objects.get(pk=first.pk) if same else receive(world, number="SYN-OTHER")
    held = current_assignment(other)
    reviewed = inspections.preview(other)
    assert len(reviewed.requests) == 1 and reviewed.requests[0].previous == prior

    # The first decision exists only in its signing transaction. The second quality
    # person has an independent account, so the signer lock cannot serialize the choices.
    outcome = run_interleaved(
        monkeypatch,
        inspections,
        "record_event",
        lambda: choose(world, first, "tightened", who="author"),
        lambda: choose(world, other, "reduced", who="independent", basis=reviewed.basis),
    )
    signed, refused = outcome["first"], outcome["second"]
    assert isinstance(signed, Lot) and signed.pk == first.pk, signed
    assert isinstance(refused, ValidationError), refused
    if same:
        assert refused.messages == ["Record changed. Reload and review before signing."]
    else:
        assert refused.messages == [inspections.STALE]
        assert current_assignment(other) == held
        assert Lot.objects.get(pk=other.pk).revision == other.revision

    decision = InspectionDecision.objects.get(lot=first)
    assert decision.receipt == current_receipt(first)
    assert decision.series == reviewed.requests[0].series
    assert decision.previous == prior
    assert decision.sequence == (2 if prior else 1)
    assert decision.severity == "tightened"
    [bound] = current_assignment(first).payload["inspections"]
    assert bound["decision"] == decision.pk and bound["receipt"] == decision.receipt_id
    assert InspectionDecision.objects.count() == decision.sequence
    assert AuditEvent.objects.filter(action="lot.inspection_selected").count() == decision.sequence
    assert (
        ElectronicSignature.objects.filter(meaning=inspections.MEANING).count() == decision.sequence
    )

    if not same:
        # Only a fresh review can take the next position and point to this decision.
        choose(world, other, "reduced", who="independent")
        successor = InspectionDecision.objects.get(lot=other)
        assert successor.series == decision.series
        assert successor.previous == decision and successor.sequence == decision.sequence + 1
        assert successor.severity == "reduced"
