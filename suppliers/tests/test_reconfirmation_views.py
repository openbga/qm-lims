"""Staff surfaces, time boundaries and read-only copies of signed supplier comparisons."""

import json
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from planning.reminders import reminders
from suppliers import intervals
from suppliers.models import SupplierQualification
from suppliers.tests.test_comparison import ready, sign
from suppliers.tests.test_reconfirmation import day, pending, qualify, receive
from suppliers.tests.test_reconfirmation import supply as supply  # noqa: F401
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from tests.test_lot_record_export import export, section, unpack
from tests.test_supplier_reliance import person
from tests.test_supplier_reliance_views import basis_of, signing, text
from trending.review import read

pytestmark = pytest.mark.django_db(transaction=True)
KIND = "supplier_reconfirmation"


def test_new_intervals_are_optional_positive_and_visible_to_the_second_signer(supply, client):
    people = supply["people"]
    client.force_login(people["author"])
    new = reverse("suppliers:qualification_new", args=[supply["supplier"].pk])
    url = f"{new}?material={supply['material'].pk}"
    form = client.get(url).context["form"]
    for field in ("every_lots", "every_months", "initial_lots"):
        assert not form[field].field.required and form[field].value() is None
    posted = {
        "test_codes": ["assay"],
        "basis": "Synthetic qualification",
        "evidence_ref": "SYN-RC-1",
        "valid_from": day(-30),
        "valid_until": day(300),
        "every_lots": 3,
        "every_months": 2,
        "initial_lots": 1,
        "reason": "Synthetic assessment",
    }
    for field in ("every_lots", "every_months", "initial_lots"):
        assert client.post(url, {**posted, field: 0}).status_code == 422
    assert not SupplierQualification.objects.exists()
    assert client.post(url, posted).status_code == 302
    q = SupplierQualification.objects.get()
    approve = reverse("suppliers:qualification_approve", args=[q.pk])
    assert client.get(approve).status_code == 403
    client.force_login(people["approver"])
    body = text(client.get(approve))
    assert "1 before first reliance" in body and "Every 3 lots" in body and "Every 2 months" in body
    assert client.post(approve, signing(people["approver"], q)).status_code == 302
    q.refresh_from_db()
    assert q.state == "approved" and (q.every_lots, q.every_months, q.initial_lots) == (3, 2, 1)


@pytest.mark.parametrize("outcome", ["confirm", "do_not_confirm"])
def test_lot_signing_checks_independence_current_records_and_shows_signed_history(
    supply, client, django_user_model, outcome
):
    people = supply["people"]
    qualify(supply)
    q = qualify(supply, every_lots=1, every_months=2)
    lot = receive(supply, 1)
    later = receive(supply, 2)
    item = pending(q)
    url = reverse(f"suppliers:{outcome}", args=[item.pk, lot.pk])
    detail = reverse("quality:lot_detail", args=[lot.pk])
    qualification = reverse("suppliers:qualification_detail", args=[q.pk])
    supplier = reverse("suppliers:detail", args=[q.supplier_id])
    client.force_login(people["approver"])
    assert client.get(url).status_code == 403
    due_page = text(client.get(detail))
    assert "Due for testing in full" in due_page
    assert 'href="#supplier-comparisons-heading"' in due_page
    blocked = text(client.get(reverse("quality:lot_detail", args=[later.pk])))
    assert "Supplier results on hold" in blocked and lot.number in blocked and url not in blocked
    ready(supply, lot)
    auditor = person(django_user_model, "synthetic_reader", "auditor")
    client.force_login(auditor)
    for record in (qualification, supplier):
        body = text(client.get(record))
        assert (
            "Every 1 lot" in body
            and f"Due on {lot.number}" in body
            and "Supplier results on hold" in body
        )
    body = text(client.get(supplier))
    assert "No interval" in body and "None signed" in body
    body = text(client.get(detail))
    assert "99.60" in body and "100.25" in body and "0.65" in body and url not in body
    assert client.get(url).status_code == 403 and client.post(url).status_code == 403
    reviewer = people["reviewer"]
    reviewer.groups.add(Group.objects.get(name="quality"))
    client.force_login(reviewer)
    denied = client.get(url)
    assert denied.status_code == 403 and 'name="pin"' not in text(denied)
    assert "Another quality person" in text(denied)
    client.force_login(people["approver"])
    assert url in text(client.get(detail))
    before = text(client.get(url))
    assert "Lab minus supplier" in before and "0.65" in before
    form = {"basis": basis_of(before), **signing(people["approver"], item)}
    stale = client.post(url, {**form, "basis": "0" * 64})
    assert stale.status_code == 422 and "comparison changed" in text(stale)
    result = client.post(url, form)
    assert result.status_code == 302 and result.url == detail
    assert client.post(url, form).status_code == 403
    client.force_login(auditor)
    signed = text(client.get(detail))
    assert "Checked against the evidence" in signed and "0.65" in signed
    body = text(client.get(supplier))
    if outcome == "confirm":
        assert "Confirmed" in body and "1 lot remaining" in body
        assert intervals.months_after(day(), 2).isoformat() in body
        assert "Supplier results on hold" not in body
    else:
        assert "Not confirmed" in body and "Later lot required" in body
        assert "Revoked" in text(client.get(qualification))


def test_elapsed_month_reminder_uses_the_local_day_then_clears(supply, client):
    with timezone.override("America/New_York"):
        q = qualify(supply, every_months=1, valid_from=day(-40))
        due = intervals.months_after(q.valid_from, 1)
        assert reminders(due - timedelta(days=1), 90, KIND) == []
        (today,) = reminders(due, 0, KIND)
        assert today.on == due and today.status == "Due today"
        assert today.href == reverse("suppliers:qualification_detail", args=[q.pk])
        assert reminders(day(), 0, KIND)[0].on == due
        client.force_login(supply["people"]["approver"])
        page = client.get(reverse("planning:reminders"), {"kind": KIND})
        assert page.context["invalid"] is None and today.href in text(page)
        assert "Supplier reconfirmation" in text(page)
        lot = receive(supply, 1)
        ready(supply, lot)
        signed = sign(supply, pending(q), lot)
        assert reminders(day(), 90, KIND) == []
        again = intervals.months_after(timezone.localdate(signed.signed_at), 1)
        assert reminders(again, 0, KIND)[0].on == again


def test_many_receipts_do_not_add_queries_per_lot_for_supplier_or_reminders(supply, client):
    q = qualify(supply, every_lots=100, every_months=1)
    url = reverse("suppliers:detail", args=[q.supplier_id])
    client.force_login(supply["people"]["approver"])
    receive(supply, 1, assigned=False)
    assert client.get(url).status_code == 200
    with CaptureQueriesContext(connection) as first:
        assert client.get(url).status_code == 200
    for key in range(2, 25):
        receive(supply, key, assigned=False)
    with CaptureQueriesContext(connection) as many:
        page = text(client.get(url))
    assert "SYN-LOT-24" in page
    assert len(many) <= len(first) <= 30
    with CaptureQueriesContext(connection) as rows:
        assert len(reminders(day(), 0, KIND)) == 1
    assert len(rows) == 1


@pytest.mark.parametrize("outcome", ["confirmed", "not_confirmed"])
def test_export_and_review_include_comparisons_signed_in_period(supply, django_user_model, outcome):
    q = qualify(supply, every_lots=1)
    lot = receive(supply, 1, on=day(-10))
    other = receive(supply, 2)
    ready(supply, lot)
    item = sign(supply, pending(q), lot, outcome=outcome)
    auditor = person(django_user_model, "synthetic_reader", "auditor")
    _, _, members = unpack(export({"lot": lot}, actor=auditor))
    record = json.loads(members["record.json"])
    (row,) = section(record, "supplier_comparisons")["records"]
    assert row["fields"]["evidence"] == item.evidence
    assert row["fields"]["state"] == outcome and other.number not in members["record.json"].decode()
    assert any(
        s["fields"]["object_type"] == "suppliers.reconfirmation"
        and s["fields"]["meaning"] == f"supplier_{outcome}"
        for s in record["signatures"]
    )
    assert any(
        event["fields"]["object_type"] == "suppliers.reconfirmation"
        and event["fields"]["object_id"] == str(item.pk)
        for event in record["audit_trail"]
    )
    assert not read(q.material, day(-10), day(-1)).table("supplier_comparisons").rows
    (row,) = read(q.material, day(), day()).table("supplier_comparisons").rows
    assert row["lot"] == lot.number and row["qualification"] == q.label
    assert row["outcome"] == item.get_state_display() and row["comparison"] == item.label
    assert row["lab"] == "100.25" and row["stated"] == "99.60" and row["difference"] == "0.65"
    assert row["lab_meets"] == row["supplier_meets"] == "Yes"
    signature = next(
        s["fields"]
        for s in record["signatures"]
        if s["fields"]["object_type"] == "suppliers.reconfirmation"
    )
    assert row["signer"] == signature["signer_name"]
