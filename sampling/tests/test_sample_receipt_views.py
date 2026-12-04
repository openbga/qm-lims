"""The pages of lot samples: list, record, receipt, assessment, move and disposal."""

from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from catalog.tests.factories import PIN
from sampling import receipts
from sampling.models import SampleCustody, SampleReceipt

from .test_sample_receipt import deviating, place, receive
from .test_services import assign, ready, sample  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def lot_samples(people, ready):  # noqa: F811
    assign(people, ready)
    return {
        "lot": ready["lot"],
        "new": sample(people, ready, reference="SYN-S-NEW").sample,
        "pending": sample(people, ready, reference="SYN-S-PEND").sample,
        "at": place(people),
    }


def page(client, user, name, *args, query=""):
    client.force_login(user)
    response = client.get(reverse(name, args=args) + query)
    return response, response.content.decode()


def test_an_analyst_records_a_receipt_from_the_sample_record(client, people, lot_samples):
    taken = lot_samples["new"]
    _, body = page(client, people["analyst"], "sampling:sample_detail", taken.pk)
    receive_url = reverse("sampling:sample_receive", args=[taken.pk])
    assert f'href="{receive_url}"' in body and "Not received" in body
    form = client.get(receive_url).content.decode()
    assert 'name="identity_ok"' in form and "Stored in" in form
    fields = {
        "received_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
        "quantity": "58.25",
        "identity_ok": "yes",
        "container_ok": "yes",
        "quantity_ok": "no",
        "condition": "not_stated",
        "location": lot_samples["at"].pk,
    }
    refused = client.post(receive_url, fields)
    assert refused.status_code == 422
    assert "Describe what the checks on receipt found." in refused.content.decode()
    assert not SampleReceipt.objects.exists()
    done = client.post(receive_url, {**fields, "observations": "About half (synthetic)."})
    assert done.status_code == 302
    receipt = SampleReceipt.objects.get(sample=taken)
    assert receipt.status == "pending" and receipt.quantity == Decimal("58.25")
    _, body = page(client, people["analyst"], "sampling:sample_detail", taken.pk)
    assert "Awaiting quality assessment" in body and "there is not enough for the tests" in body
    assert f'href="{receive_url}"' not in body
    assert client.get(receive_url).status_code == 302  # already recorded: back to the record


def test_quality_assesses_a_receipt_it_neither_received_nor_sampled(client, people, lot_samples):
    taken = lot_samples["pending"]
    deviating(people, taken, lot_samples["at"], actor="dual")
    assess_url = reverse("sampling:receipt_assess", args=[taken.pk])
    _, body = page(client, people["dual"], "sampling:sample_detail", taken.pk)
    assert f'href="{assess_url}"' not in body and "another quality person" in body
    assert client.get(assess_url).status_code == 403
    _, body = page(client, people["approver"], "sampling:sample_detail", taken.pk)
    assert f'href="{assess_url}"' in body
    form = client.get(assess_url).content.decode()
    assert "Cap loose on arrival" in form and 'name="pin"' in form
    receipt = SampleReceipt.objects.get(sample=taken)
    stale = client.post(
        assess_url,
        {
            "decision": "reject",
            "reason": "Contents exposed (synthetic).",
            "signature_username": people["approver"].username,
            "pin": PIN,
            "expected_revision": receipt.revision + 1,
        },
    )
    assert stale.status_code == 422 and "Reload and review the receipt" in stale.content.decode()
    signed = client.post(
        assess_url,
        {
            "decision": "reject",
            "reason": "Contents exposed (synthetic).",
            "signature_username": people["approver"].username,
            "pin": PIN,
            "expected_revision": receipt.revision,
        },
    )
    assert signed.status_code == 302
    receipt.refresh_from_db()
    assert receipt.status == "rejected" and receipt.decided_by == people["approver"]
    _, body = page(client, people["analyst"], "sampling:sample_detail", taken.pk)
    assert "Rejected on receipt" in body and "Sample the lot again" in body


def test_a_received_sample_is_moved_and_disposal_waits_for_the_lot(client, people, lot_samples):
    taken = lot_samples["new"]
    receive(people, taken, lot_samples["at"])
    there = place(people, "SYN-SHELF-2", "15–25 °C")
    _, body = page(client, people["approver"], "sampling:sample_detail", taken.pk)
    move_url = reverse("sampling:sample_move", args=[taken.pk])
    dispose_url = reverse("sampling:sample_dispose", args=[taken.pk])
    assert f'href="{move_url}"' in body and f'href="{dispose_url}"' not in body
    assert "Disposal waits until the lot is decided." in body
    assert client.get(dispose_url).status_code == 302
    moved = client.post(move_url, {"to_location": there.pk, "reason": "Fridge defrost"})
    assert moved.status_code == 302
    assert receipts.current_location(taken) == there
    _, body = page(client, people["approver"], "stability:location_detail", there.pk)
    assert "SYN-S-NEW" in body and "Lot samples held here" in body
    assert "or record their disposal, before retiring it" in body
    _, body = page(client, people["reviewer"], "sampling:sample_detail", taken.pk)
    assert f'href="{move_url}"' not in body
    assert client.get(move_url).status_code == 403


def test_a_rejected_sample_is_disposed_of_from_its_record(client, people, lot_samples):
    taken = lot_samples["pending"]
    receipt = deviating(people, taken, lot_samples["at"])
    receipts.assess_receipt(
        actor=people["approver"],
        pin=PIN,
        receipt=receipt,
        expected_revision=receipt.revision,
        accept=False,
        reason="Contents exposed (synthetic).",
    )
    dispose_url = reverse("sampling:sample_dispose", args=[taken.pk])
    _, body = page(client, people["analyst"], "sampling:sample_detail", taken.pk)
    assert f'href="{dispose_url}"' in body
    refused = client.post(dispose_url, {"method": "", "reason": "Rejected"})
    assert refused.status_code == 422
    done = client.post(dispose_url, {"method": "Chemical waste", "reason": "Rejected on receipt"})
    assert done.status_code == 302
    assert SampleCustody.objects.get(sample=taken).kind == "disposed"
    _, body = page(client, people["analyst"], "sampling:sample_detail", taken.pk)
    assert "Disposed of" in body and "Chemical waste" in body
    assert f'href="{dispose_url}"' not in body


def test_the_sample_list_filters_by_status_and_location(client, people, lot_samples):
    receive(people, lot_samples["new"], lot_samples["at"])
    deviating(people, lot_samples["pending"], lot_samples["at"])
    other = place(people, "SYN-SHELF-2", "15–25 °C")
    response, body = page(client, people["auditor"], "sampling:sample_list")
    assert response.status_code == 200 and "SYN-S-NEW" in body and "SYN-S-PEND" in body
    assert reverse("sampling:sample_list") in body  # the section's tab
    _, body = page(client, people["auditor"], "sampling:sample_list", query="?status=pending")
    assert "SYN-S-PEND" in body and "SYN-S-NEW" not in body
    _, body = page(client, people["auditor"], "sampling:sample_list", query=f"?location={other.pk}")
    assert "SYN-S-NEW" not in body and "SYN-S-PEND" not in body
    _, body = page(client, people["auditor"], "sampling:sample_list", query="?q=PEND")
    assert "SYN-S-PEND" in body and "SYN-S-NEW" not in body
    _, body = page(client, people["auditor"], "sampling:lot", lot_samples["lot"].pk)
    assert reverse("sampling:sample_detail", args=[lot_samples["new"].pk]) in body
    assert "awaiting quality assessment" in body
    _, body = page(client, people["approver"], "quality:dashboard")
    assert "Sample receipts to assess" in body
