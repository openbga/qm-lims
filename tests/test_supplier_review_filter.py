"""The material lot list's "Supplier results awaiting my acceptance" queue: lots in quarantine
with a proposed supplier result the signed-in reviewer may accept by the independence rule of
quality.reliance.accept_result (its predicate acceptance_denial)."""

import pytest
from django.urls import reverse

from quality import reliance
from quality import services as quality
from quality.models import Lot, SupplierResultAcceptance
from quality.views import MY_SUPPLIER_RESULTS
from tests.test_supplier_certificates import certify, correct
from tests.test_supplier_reliance import (
    accept,
    build_reliance_world,
    fully_stated,
    person,
    propose,
    qualify,
    receive,
)

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def world(django_user_model):
    data = build_reliance_world(django_user_model)
    # The candidate reviewer also holds the analyst role, so they can author each record.
    data["people"]["both"] = person(django_user_model, "rf_both", "analyst", "reviewer")
    qualify(data)
    return data


def build_lots(data):
    """{case: lot}: "both" is each kind of author of one lot's proposal; "signable" holds a
    proposal "both" may accept beside an earlier one they proposed; "accepted" holds only an
    accepted result."""
    numbers = iter(range(1, 20))

    def lot():
        return receive(data, data["rules"], number=f"SYN-RF-{next(numbers):03d}")

    lots = {}
    lots["proposer"] = lot()
    propose(data, certify(data, fully_stated(), lot=lots["proposer"]), who="both")
    lots["certificate recorder"] = lot()
    propose(data, certify(data, fully_stated(), lot=lots["certificate recorder"], actor="both"))
    # A record the current certificate record corrects was recorded by "both".
    lots["earlier certificate recorder"] = lot()
    original = certify(data, fully_stated(), lot=lots["earlier certificate recorder"], actor="both")
    propose(data, correct(data, original, fully_stated(), notes="Notes added"))
    lots["receipt author"] = lot()
    receipt = quality.current_receipt(lots["receipt author"])
    values = {name: getattr(receipt, name) for name in quality.RECEIPT_FIELDS}
    quality.correct_receipt(
        actor=data["people"]["both"],
        receipt=receipt,
        reason="Supplier lot number misread",
        **(values | {"supplier_lot": "SUP-LOT-SYN-002"}),
    )
    propose(data, certify(data, fully_stated(), lot=lots["receipt author"]))
    lots["signable"] = lot()
    certificate = certify(data, fully_stated(), lot=lots["signable"])
    propose(data, certificate, "impurity", who="both")  # Earlier, and not theirs to accept.
    propose(data, certificate, "assay")
    propose(data, certificate, "tamc")
    lots["accepted"] = lot()
    accept(data, propose(data, certify(data, fully_stated(), lot=lots["accepted"])))
    return lots


def proposals(lot):
    return SupplierResultAcceptance.objects.filter(lot=lot, state="proposed")


def test_awaiting_my_acceptance_mirrors_the_acceptance_rule(world, client):
    lots = build_lots(world)
    both = world["people"]["both"]
    found = reliance.lots_with_results_to_accept(both)
    # 1. Exactly the lot holding a proposal "both" authored nothing of.
    assert list(found.values_list("pk", flat=True)) == [lots["signable"].pk]
    signable = proposals(lots["signable"])
    earliest = min(a.proposed_at for a in signable if a.proposed_by != both)
    assert min(a.proposed_at for a in signable) < earliest
    assert found.get().waiting_since == earliest
    # 2. For every lot with a proposal, listed exactly when the service's predicate allows one.
    awaiting = Lot.objects.filter(supplier_acceptances__state="proposed").distinct()
    assert awaiting.count() == 5
    for lot in awaiting:
        allowed = any(not reliance.acceptance_denial(both, a) for a in proposals(lot))
        assert (lot in found) == allowed, lot.number
    assert lots["accepted"] not in found
    # A reviewer who authored nothing sees every lot with a proposal.
    assert set(reliance.lots_with_results_to_accept(world["people"]["reviewer"])) == set(awaiting)
    # 3. The lot list's queue shows exactly those rows, and its search still applies.
    client.force_login(both)
    url = reverse("quality:lot_list")
    response = client.get(url, {"queue": MY_SUPPLIER_RESULTS})
    assert response.status_code == 200
    assert response.context["page_obj"].paginator.count == 1
    assert "Supplier results awaiting my acceptance" in response.content.decode()
    for case, expected in (("signable", 1), ("proposer", 0)):
        query = {"queue": MY_SUPPLIER_RESULTS, "q": lots[case].number}
        assert client.get(url, query).context["page_obj"].paginator.count == expected


def test_awaiting_my_acceptance_is_empty_without_the_reviewer_role(world, client):
    lot = world["lot"]
    propose(world, certify(world, fully_stated(), lot=lot))
    reviewer = world["people"]["reviewer"]
    assert reliance.lots_with_results_to_accept(reviewer).get() == lot
    # 4. An analyst, quality or an inactive reviewer gets no rows.
    for name in ("analyst2", "quality", "admin"):
        assert not reliance.lots_with_results_to_accept(world["people"][name]).exists()
    client.force_login(world["people"]["analyst2"])
    response = client.get(reverse("quality:lot_list"), {"queue": MY_SUPPLIER_RESULTS})
    assert response.context["page_obj"].paginator.count == 0
    reviewer.is_active = False
    reviewer.save(update_fields=["is_active"])
    assert not reliance.lots_with_results_to_accept(reviewer).exists()
