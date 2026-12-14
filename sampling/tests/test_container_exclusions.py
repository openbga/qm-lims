"""A supplier statement or supplementary blend never supplies container identity."""

import json
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from analytical import gates
from analytical import services as testing
from catalog.tests.factories import PIN
from core.models import AuditEvent
from core.services import approve_rule, save_rule
from quality import reliance
from quality.models import SupplierResultAcceptance
from sampling import containers, services
from sampling.tests.container_cases import (
    assign,
    collect,
    complete,
    configure,
    item,
    qualify,
    receive,
    release,
    rows,
    version,
)
from suppliers import qualification
from suppliers.services import create_supplier
from tests.receipts import supplier_receipt
from tests.test_lot_record_export import export, unpack
from tests.test_supplier_certificates import certify, stated
from tests.test_supplier_reliance import accept, propose

pytestmark = pytest.mark.django_db(transaction=True)


def composite(lot, *identifiers):
    return item(lot, "BLEND", members=tuple(r.reference for r in rows(lot, identifiers)))


def test_composite_names_only_individuals_in_its_own_event_and_enforces_maximum(people):
    data = configure(people, maximum=3)
    lot = receive(data)
    collect(data, lot, "C0", total=4, deviation="Three further samples planned")
    for ids, error in [
        (("C0", "C1"), "from this record"),
        (("C1", "C1"), "distinct"),
        (("C1",), "2 to 3"),
        (("C1", "C2", "C3", "C4"), "2 to 3"),
    ]:
        with pytest.raises(ValidationError, match=error):
            collect(data, lot, "C1", "C2", "C3", total=4, extra=[composite(lot, *ids)])
    assert lot.samples.count() == 1
    head = collect(data, lot, "C1", "C2", "C3", total=4, extra=[composite(lot, "C1", "C2", "C3")])
    blend = head.sources.get(kind="composite")
    assert set(blend.members) == set(
        head.sources.filter(kind="container").values_list("sample_id", flat=True)
    )
    assert containers.coverage(lot).composites == {blend.sample_id: blend.members}


def test_no_composite_without_approved_size(people):
    data = configure(people)
    lot = receive(data)
    with pytest.raises(ValidationError, match="approved composite size"):
        collect(data, lot, "C1", "C2", total=2, extra=[composite(lot, "C1", "C2")])


def test_a_composite_answers_an_ordinary_test_only_and_records_why(people, client):
    data = configure(people, mixed=True, maximum=2)
    qualify(data)
    lot = receive(data)
    head = collect(data, lot, "C1", "C2", total=2, extra=[composite(lot, "C1", "C2")])
    blend = head.sources.get(kind="composite").sample
    (first, second), _ = assign(data, lot)
    complete(data, first)
    for extra, code in [(False, "finish"), (True, "identity")]:
        (test,), _ = testing.assign_tests(
            actor=people["analyst"],
            sample=blend,
            supplementary=extra,
            reason="Synthetic composite comparison",
        )
        assert test.test_code == code
        complete(data, test)
    assert any("Container C2" in reason for reason in gates.lot_blockers(lot))
    client.force_login(people["auditor"])
    detail = client.get(reverse("quality:lot_detail", args=[lot.pk])).content.decode()
    assert "A composite cannot answer" in detail and "Container C1" in detail
    complete(data, second)
    released = release(data, lot)
    facts = released.disposition_evidence["analytical"]
    assert sorted(r["test_code"] for r in facts["results"]) == ["finish", "identity", "identity"]
    (excluded,) = facts["supplementary_results"]
    assert excluded["test"] == test.pk and "A composite cannot answer" in excluded["reason"]
    data["lot"] = released
    _, _, files = unpack(export(data))
    notes = json.loads(files["record.json"])["container_requirements"]
    assert "identity" in notes["tests"] and "composite" in notes["exclusions"]


def supplied(people, *, ordinary=False):
    data = configure(people, mixed=True)
    if ordinary:
        version(data, scope="ordinary", marked=False)
    qualify(data)
    rule = save_rule(
        actor=people["author"],
        code="syn-supplier",
        segment="chemical",
        policy={
            "required_tests": ["identity", "finish"],
            "supplier_results": {"own_tests": []},
            "review_meaning": "reviewed",
            "disposition_meaning": "approved",
        },
        effective_from=timezone.now() - timedelta(days=1),
        effective_until=timezone.now() + timedelta(days=365),
        reason="Synthetic site allows supplier evidence",
    )
    data["rules"] = approve_rule(
        actor=people["approver"],
        pin=PIN,
        rule=rule,
        expected_revision=rule.revision,
        reason="Independent review",
    )
    supplier = create_supplier(
        actor=people["author"],
        code="syn-materials",
        name="Synthetic Materials",
        location="Synthetic Street",
        reason="Synthetic supplier",
    )
    q = qualification.record_qualification(
        actor=people["author"],
        supplier=supplier,
        material=data["material"],
        test_codes=["identity", "finish"],
        basis="Synthetic certificate review",
        evidence_ref="SYN-QUAL-01",
        valid_from=timezone.localdate() - timedelta(days=30),
        valid_until=timezone.localdate() + timedelta(days=30),
        reason="Synthetic approval",
    )
    qualification.approve_qualification(
        actor=people["approver"],
        pin=PIN,
        qualification=q,
        expected_revision=q.revision,
        reason="Independent approval",
    )
    lot = data["lot"] = receive(
        data, scopes=["ordinary"] if ordinary else None, receipt=supplier_receipt(supplier)
    )
    certificate = certify(
        data,
        [
            stated(
                "identity", outcome="conforms", wording="Matches", method="VIS", limits="Matches"
            ),
            stated("finish", "100", method="FIN", limits="98 to 102%"),
        ],
        actor="analyst",
        issued_on=timezone.localdate(),
    )
    lot.refresh_from_db()
    return data, certificate


def test_proposal_refused_despite_qualified_supplier_but_ordinary_line_is_allowed(people, client):
    data, certificate = supplied(people)
    lot = data["lot"]
    client.force_login(people["analyst"])
    detail = client.get(reverse("quality:lot_detail", args=[lot.pk])).content.decode()
    assert "A supplier result cannot answer" in detail
    with pytest.raises(ValidationError, match="each sampled container"):
        propose(data, certificate, "identity")
    assert not SupplierResultAcceptance.objects.exists()
    event = AuditEvent.objects.get(action="supplier_result.refused")
    assert event.after["test_code"] == "identity"
    ordinary = propose(data, certificate, "finish")
    accept(data, ordinary, pin=PIN)
    collect(data, lot, "C1", "C2", total=2)
    (first, second), _ = assign(data, lot)
    complete(data, first)
    complete(data, second)
    released = release(data, lot)
    facts = released.disposition_evidence["analytical"]
    assert [r["test_code"] for r in facts["supplier_results"]] == ["finish"]


def test_acceptance_rechecks_current_mark_after_a_new_assignment(people):
    data, certificate = supplied(people, ordinary=True)
    lot = data["lot"]
    proposed = propose(data, certificate, "identity")
    services.assign_requirements(
        actor=people["analyst"],
        lot=lot,
        material=data["material"],
        stage="incoming",
        scope="general",
        reason="Apply the marked specification before sampling",
    )
    with pytest.raises(ValidationError, match="each sampled container"):
        accept(data, proposed, pin=PIN)
    proposed.refresh_from_db()
    assert proposed.state == "proposed"
    assert any("each sampled container" in msg for msg in reliance.standing_problems(proposed))
