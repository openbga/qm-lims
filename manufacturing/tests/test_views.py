"""A material lot or a shipment can lead to several manufacturing batches."""

import json
from urllib.parse import quote

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.models import AuditEvent, ElectronicSignature
from manufacturing import services, views
from manufacturing.models import Batch, Link
from reporting import lot_record
from reporting.tests.test_certificate_pdf import pdf_text
from tests.test_lot_receipt import PIN
from tests.test_lot_record_export import section, unpack

from .conftest import EVIDENCE, SOURCE

pytestmark = pytest.mark.django_db


def url(name, obj=None):
    return reverse("manufacturing:" + name, args=[obj.pk] if obj else [])


def results(client, **filters):
    response = client.get(url("list"), filters)
    assert response.status_code == 200
    return [(b.number, b.system, b.materials, b.shipments) for b in response.context["page_obj"]]


def test_search_exact_trace_and_history_without_cross_system_joins(client, people, lots, batch):
    actor = people["quality"]
    client.force_login(people["reviewer"])
    second = services.record_batch(
        actor=actor, lot=lots[1], system=batch.system, number="SYN-BATCH-2", **EVIDENCE
    )
    other = services.record_batch(
        actor=actor, lot=lots[2], system="SYN-Other", number=batch.number, **EVIDENCE
    )
    dispatch = "SYN-ship/A + & = 1"
    for item in (batch, second, other):
        services.record_link(
            actor=actor, batch=item, shipment=dispatch, expected_revision=1, **EVIDENCE
        )
    services.record_link(actor=actor, batch=batch, lot=lots[1], expected_revision=2, **EVIDENCE)
    old = services.record_link(
        actor=actor, batch=batch, shipment="SYN-split", expected_revision=3, **EVIDENCE
    )
    first = (batch.number, batch.system, 2, 2)
    next_batch = (second.number, second.system, 1, 1)
    separate = (other.number, other.system, 1, 1)
    assert results(client, lot=lots[0].number) == [first]
    assert results(client, lot=lots[1].number, sort="-number") == [next_batch, first]
    assert results(client, lot=lots[2].number, system=batch.system) == []
    assert results(client, shipment=dispatch, lot=lots[0].number) == [first]
    assert results(client, shipment=dispatch, system=batch.system, sort="number") == [
        first,
        next_batch,
    ]
    assert results(client, shipment=dispatch, sort="system") == [separate, first, next_batch]
    assert results(client, shipment=dispatch.lower()) == []
    assert results(client, q="ship/a", sort="system") == [separate, first, next_batch]
    assert results(client, q="sYn-LoT-1", sort="system") == [separate, first]
    assert results(client, q="split") == [first]
    assert results(client, q="other") == [separate]
    html = client.get(url("detail", batch)).content.decode()
    assert f"?system={batch.system}&amp;shipment={quote(dispatch)}" in html
    assert "SYN-LOT-1<" in html and "SYN-LOT-10" not in html
    assert reverse("quality:lot_detail", args=[lots[1].pk]) in html
    services.revise_link(
        actor=actor, link=old, withdraw=True, reason="Duplicate", expected_revision=4
    )
    assert results(client, q="split") == results(client, shipment=old.shipment) == []
    assert results(client, lot=lots[0].number) == [(batch.number, batch.system, 2, 1)]
    detail = client.get(url("detail", batch))
    assert [s.shipment for s in detail.context["shipments"]] == [dispatch]
    assert [m.lot for m in detail.context["materials"]] == lots[:2]
    assert len(detail.context["history"]) == 5
    assert "Withdrew · Shipment SYN-split" in detail.content.decode()


def test_every_role_can_trace_but_only_quality_can_record(client, people, batch, django_user_model):
    first = batch.links.get()
    reads = [url("list"), url("detail", batch)]
    writes = [
        url("new"),
        url("material", batch),
        url("shipment", batch),
        url("correct", first),
        url("withdraw", first),
    ]
    for target in reads + writes:
        assert client.get(target).status_code == 302
    nobody = django_user_model.objects.create_user("synthetic_visitor", is_superuser=True)
    client.force_login(nobody)
    for target in reads + writes:
        assert client.get(target).status_code == 403
        if target in writes:
            assert client.post(target).status_code == 403
    for role in ("quality", "analyst", "admin", "auditor", "reviewer"):
        client.force_login(people[role])
        page = client.get(reads[0])
        detail = client.get(reads[1])
        assert page.status_code == detail.status_code == 200
        assert ("New manufacturing batch" in page.content.decode()) == (role == "quality")
        assert ("Record shipment" in detail.content.decode()) == (role == "quality")
        assert ("Correct reference" in detail.content.decode()) == (role == "quality")
        for target in writes:
            assert client.get(target).status_code == (200 if role == "quality" else 403)
            if role != "quality":
                assert client.post(target).status_code == 403
    assert batch.links.count() == 1
    client.force_login(people["quality"])
    assert client.post(reads[0]).status_code == client.post(reads[1]).status_code == 405
    assert client.put(writes[0]).status_code == 405
    csrf = Client(enforce_csrf_checks=True)
    csrf.force_login(people["quality"])
    assert csrf.post(writes[0]).status_code == 403


def test_forms_follow_source_record_and_recheck_stale_links(client, people, lots):
    client.force_login(people["quality"])
    listing = client.get(reverse("quality:lot_list")).content.decode()
    lot = client.get(reverse("quality:lot_detail", args=[lots[0].pk])).content.decode()
    assert url("list") in listing
    assert f"{url('list')}?lot={lots[0].number}" in lot
    assert "No manufacturing batches yet" in client.get(url("list")).content.decode()
    posted = SOURCE | EVIDENCE | {"lot": lots[0].pk}
    invalid = client.post(url("new"), posted | {"document": "  "})
    assert invalid.status_code == 422 and "document" in invalid.context["form"].errors
    assert not Batch.objects.exists()
    created = client.post(url("new"), posted)
    batch = Batch.objects.get()
    detail = url("detail", batch)
    assert created.url == detail
    assert client.post(url("new"), posted).status_code == 422
    form = client.get(url("material", batch)).context["form"]
    assert form.initial["expected_revision"] == 1
    assert (
        client.post(
            url("material", batch),
            EVIDENCE
            | {
                "lot": lots[1].pk,
                "expected_revision": 1,
            },
        ).url
        == detail
    )
    shipment = EVIDENCE | {"shipment": "SYN-OUT", "expected_revision": 1}
    stale = client.post(url("shipment", batch), shipment)
    assert stale.status_code == 422 and services.STALE in stale.content.decode()
    assert client.post(url("shipment", batch), shipment | {"expected_revision": 2}).url == detail
    entered = Link.objects.get(shipment="SYN-OUT")
    correct = EVIDENCE | {"version": "B", "expected_revision": 3}
    assert client.post(url("correct", entered), correct).url == detail
    replacement = Link.objects.get(replaces=entered)
    assert replacement.version == "B"
    assert client.get(url("correct", entered)).url == detail
    assert (
        client.post(
            url("withdraw", entered),
            {
                "expected_revision": 4,
                "reason": "Stale",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            url("withdraw", replacement),
            {
                "expected_revision": 4,
                "reason": "  ",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            url("withdraw", replacement),
            {
                "expected_revision": 4,
                "reason": "Wrong shipment",
            },
        ).url
        == detail
    )
    assert not services.current().filter(shipment="SYN-OUT").exists()
    assert "Wrong shipment" in client.get(detail).content.decode()
    assert (
        "These filters cannot be applied"
        in client.get(url("list"), {"lot": "X" * 81}).content.decode()
    )


def test_unchanging_query_count_and_independent_page_numbers(client, people, batch):
    client.force_login(people["auditor"])

    def count():
        with CaptureQueriesContext(connection) as queries:
            response = client.get(url("detail", batch))
            assert response.status_code == 200
        return len(queries)

    def ship(n):
        services.record_link(
            actor=people["quality"],
            batch=batch,
            expected_revision=n,
            shipment=f"SYN-S-{n:02}",
            **EVIDENCE,
        )

    ship(1)
    count()  # Warm the page shell.
    budget = count()
    for n in range(2, 28):
        ship(n)
    assert count() == budget
    response = client.get(url("detail", batch), {"shipments-page": 2, "changes-page": 1})
    assert len(response.context["history"]) == 25
    assert [row.shipment for row in response.context["shipments"]] == ["SYN-S-26", "SYN-S-27"]
    assert "shipments-page=1&amp;changes-page=1" in response.content.decode()


@pytest.mark.django_db(transaction=True)
def test_export_preserves_this_lots_history_without_other_materials_or_later_shipments(
    people, batch, lots
):
    actor = people["quality"]
    initial = batch.links.get()
    services.record_link(
        actor=actor,
        batch=batch,
        expected_revision=1,
        lot=lots[1],
        **(EVIDENCE | {"document": "SYN-OTHER-LOT"}),
    )
    services.record_link(
        actor=actor, batch=batch, expected_revision=2, shipment="SYN-OUT", **EVIDENCE
    )
    services.revise_link(
        actor=actor,
        link=initial,
        expected_revision=3,
        withdraw=True,
        reason="Wrong material",
    )
    services.record_link(
        actor=actor, batch=batch, expected_revision=4, shipment="SYN-LATER", **EVIDENCE
    )

    def package(lot):
        result = lot_record.export_lot_record(
            actor=people["auditor"], lot_pk=lot.pk, purpose="Synthetic trace review"
        )
        _, _, files = unpack(result)
        assert files["record.pdf"].startswith(b"%PDF-")
        printed = pdf_text(files["record.pdf"])
        assert batch.number in printed and "SYN-OUT" in printed
        if lot == lots[0]:
            assert "SYN-OTHER-LOT" not in printed and "SYN-LATER" not in printed
        else:
            assert "Wrong material" not in printed and "SYN-LATER" in printed
        return json.loads(files["record.json"])

    own = package(lots[0])
    assert "SYN-OTHER-LOT" not in json.dumps(own)
    assert "SYN-LATER" not in json.dumps(own)
    assert [r["fields"]["withdrawn"] for r in section(own, "material_links")["records"]] == [
        False,
        True,
    ]
    assert section(own, "manufacturing_batches")["records"][0]["fields"]["number"] == batch.number
    assert section(own, "batch_shipments")["records"][0]["fields"]["shipment"] == "SYN-OUT"
    events = [e["fields"] for e in own["audit_trail"]]
    assert any(e["action"] == "manufacturing.link_withdrawn" for e in events)
    assert AuditEvent.objects.filter(action=lot_record.EXPORT_ACTION).count() == 1
    other = package(lots[1])
    assert [r["fields"]["shipment"] for r in section(other, "batch_shipments")["records"]] == [
        "SYN-OUT",
        "SYN-LATER",
    ]
    assert "Wrong material" not in json.dumps(other)


def test_detail_shows_one_revision_even_if_a_link_changes_during_render(
    client, people, batch, lots, monkeypatch
):
    original = batch.links.get()
    read_revision = views._batch

    def concurrent_change(pk):
        snapshot = read_revision(pk)
        services.revise_link(
            actor=people["quality"],
            link=original,
            expected_revision=1,
            withdraw=True,
            reason="Material recorded by mistake",
        )
        return snapshot

    client.force_login(people["auditor"])
    with monkeypatch.context() as patch:
        patch.setattr(views, "_batch", concurrent_change)
        detail = client.get(url("detail", batch))
    assert detail.context["batch"].revision == 1
    assert [m.lot for m in detail.context["materials"]] == [lots[0]]
    assert list(detail.context["history"]) == [original]
    updated = client.get(url("detail", batch))
    assert updated.context["batch"].revision == 2
    assert list(updated.context["materials"]) == []
    assert "No materials linked" in updated.content.decode()
    assert results(client, lot=lots[0].number) == []
    assert results(client, system=batch.system) == [(batch.number, batch.system, 0, 0)]


@pytest.mark.django_db(transaction=True)
def test_cancellation_page_rechecks_material_use_and_withdrawal(people, lots, client):
    actor, lot = people["receiver"], lots[0]
    signer = people["quality"]
    client.force_login(signer)
    detail = reverse("quality:lot_detail", args=[lot.pk])
    cancel_url = reverse("quality:lot_cancel", args=[lot.pk])
    assert cancel_url in client.get(detail).text
    form = client.get(cancel_url).context["form"]
    batch = services.record_batch(actor=actor, lot=lot, **SOURCE, **EVIDENCE)
    blocked = client.post(
        cancel_url,
        {
            "expected_revision": form.initial["expected_revision"],
            "basis": form.initial["basis"],
            "reason": "Synthetic duplicate",
            "signature_username": signer.username,
            "pin": PIN,
        },
    )
    assert blocked.status_code == 422
    assert str(batch) in blocked.text and "The lot cannot be cancelled" in blocked.text
    assert 'name="pin"' not in blocked.text
    assert not ElectronicSignature.objects.filter(meaning="cancelled").exists()
    assert cancel_url not in client.get(detail).text
    assert str(batch) in client.get(cancel_url).text
    services.revise_link(
        actor=actor, link=batch.links.get(), expected_revision=1, withdraw=True, reason="Wrong lot"
    )
    assert cancel_url in client.get(detail).text
    assert "Sign and cancel the lot" in client.get(cancel_url).text
