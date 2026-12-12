"""Pages of a reagent lot in use: recording a lot with its supplier, storage and in-use period,
the opening, the used-up record, certificate files and what the record and list show."""

import hashlib
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from core.models import AuditEvent
from laboratory import reagent_files
from laboratory.models import ReagentCertificate, ReagentLot

from .helpers import make_reagent, synthetic_supplier

pytestmark = pytest.mark.django_db(transaction=True)


def today():
    return timezone.localdate()


def test_a_lot_is_recorded_with_its_supplier_storage_and_in_use_period(client, people):
    supplier = synthetic_supplier(people)
    client.force_login(people["analyst"])
    form = client.get(reverse("laboratory:reagent_new")).content.decode()
    assert "In-use period after opening" in form and "Storage condition" in form
    assert f'data-vr-lookup="{reverse("core:lookup", args=["suppliers"])}"' in form
    values = {
        "identifier": "RG-WEB",
        "kind": "reagent",
        "name": "Synthetic buffer",
        "registered_supplier": supplier.pk,
        "lot_number": "SUP-9",
        "received_on": today().isoformat(),
        "expiry_date": (today() + timedelta(days=90)).isoformat(),
        "storage_condition": "2–8 °C",
        "in_use_days": "28",
        "reason": "Synthetic receipt",
    }
    missing = client.post(reverse("laboratory:reagent_new"), {**values, "registered_supplier": ""})
    assert missing.status_code == 422
    assert "This field is required." in missing.content.decode()
    # A prepared solution is recorded on its own page, with the lots it was prepared from.
    prepared = client.post(
        reverse("laboratory:reagent_new"), {**values, "kind": "prepared_solution"}
    )
    assert prepared.status_code == 422
    assert "Select a valid choice." in prepared.content.decode()
    response = client.post(reverse("laboratory:reagent_new"), values)
    lot = ReagentLot.objects.get(identifier="RG-WEB")
    assert response.status_code == 302
    assert lot.registered_supplier == supplier and lot.in_use_days == 28
    assert lot.storage_condition == "2–8 °C"


def test_the_record_shows_the_opening_and_offers_it_first_once_released(client, people):
    lot = make_reagent(people, "RG-PAGE", in_use_days=14)
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    client.force_login(people["analyst"])
    page = client.get(detail).content.decode()
    assert page.index("Last day of use") < page.index(">Kind<")
    assert "Storage condition" in page and "15–25 °C" in page
    assert "14 days" in page and "Not recorded" in page
    assert "Not opened" in page and "record the day it was opened before it is used" in page
    assert reverse("laboratory:reagent_open", args=[lot.pk]) in page
    assert reverse("suppliers:detail", args=[lot.registered_supplier_id]) in page
    assert "No certificate file is attached." in page
    # A reviewer may record it used up, not opened; an auditor reads only.
    client.force_login(people["reviewer"])
    page = client.get(detail).content.decode()
    assert reverse("laboratory:reagent_open", args=[lot.pk]) not in page
    assert reverse("laboratory:reagent_used_up", args=[lot.pk]) in page
    assert client.get(reverse("laboratory:reagent_open", args=[lot.pk])).status_code == 403
    client.force_login(people["auditor"])
    page = client.get(detail).content.decode()
    for name in ("reagent_open", "reagent_used_up", "reagent_certificate_new"):
        assert reverse(f"laboratory:{name}", args=[lot.pk]) not in page, name


def test_recording_the_opening_from_its_page(client, people):
    lot = make_reagent(
        people, "RG-OPENWEB", in_use_days=10, received_on=today() - timedelta(days=20)
    )
    url = reverse("laboratory:reagent_open", args=[lot.pk])
    client.force_login(people["analyst"])
    page = client.get(url).content.decode()
    assert "in-use period of 10 days" in page and f'value="{today().isoformat()}"' in page
    stale = client.post(
        url,
        {"opened_on": today().isoformat(), "expected_revision": lot.revision - 1},
    )
    assert stale.status_code == 422 and "changed since" in stale.content.decode()
    opened_on = today() - timedelta(days=3)
    response = client.post(
        url,
        {"opened_on": opened_on.isoformat(), "note": "Bottle 1", "expected_revision": lot.revision},
        follow=True,
    )
    lot.refresh_from_db()
    assert lot.opened_on == opened_on and lot.last_use_on == opened_on + timedelta(days=9)
    page = response.content.decode()
    assert f"last day of use {lot.last_use_on.isoformat()}" in page
    assert "(end of the in-use period)" in page
    assert reverse("laboratory:reagent_open", args=[lot.pk]) not in page
    assert AuditEvent.objects.filter(action="reagent.opened", reason="Bottle 1").count() == 1


def test_recording_a_lot_used_up_from_its_page(client, people):
    lot = make_reagent(people, "RG-USEDWEB")
    url = reverse("laboratory:reagent_used_up", args=[lot.pk])
    client.force_login(people["reviewer"])
    assert client.post(url, {"reason": "", "expected_revision": lot.revision}).status_code == 422
    response = client.post(
        url, {"reason": "Bottle empty", "expected_revision": lot.revision}, follow=True
    )
    page = response.content.decode()
    assert "Lot recorded as used up." in page and "takes no further use" in page
    listed = client.get(reverse("laboratory:reagent_list"), {"status": "used_up"}).content.decode()
    assert "RG-USEDWEB" in listed and "Last day of use" in listed
    assert 'data-vr-grid-version="2"' in listed
    released = client.get(reverse("laboratory:reagent_list"), {"status": "released"})
    assert "RG-USEDWEB" not in released.content.decode()


def test_a_certificate_file_is_attached_and_downloaded_unchanged(client, people, django_user_model):
    lot = make_reagent(people, "RG-FILE", release=False)
    url = reverse("laboratory:reagent_certificate_new", args=[lot.pk])
    content = b"%PDF-1.7 synthetic certificate"
    client.force_login(people["reviewer"])
    assert client.get(url).status_code == 403
    client.force_login(people["analyst"])
    page = client.get(url).content.decode()
    assert 'enctype="multipart/form-data"' in page and "Size limit" in page
    response = client.post(
        url,
        {
            "file": SimpleUploadedFile("coa.pdf", content, content_type="application/pdf"),
            "description": "Supplier's certificate of analysis",
            "expected_revision": lot.revision,
        },
        follow=True,
    )
    stored = ReagentCertificate.objects.get(lot=lot)
    assert "Certificate file attached." in response.content.decode()
    assert stored.sha256 == hashlib.sha256(content).hexdigest()
    download = reverse("laboratory:reagent_certificate_download", args=[stored.pk])
    assert download in response.content.decode()
    client.force_login(people["auditor"])
    got = client.get(download)
    assert got.status_code == 200 and got.content == content
    assert got["Content-Type"] == "application/octet-stream"
    assert got["Content-Disposition"] == 'attachment; filename="coa.pdf"'
    assert got["X-Content-Type-Options"] == "nosniff"
    # Without a laboratory role the file is refused before it is looked up.
    outsider = django_user_model.objects.create_user("outsider", password="x-synthetic-1")
    client.force_login(outsider)
    assert client.get(download).status_code == 403
    missing = reverse("laboratory:reagent_certificate_download", args=[stored.pk + 999])
    assert client.get(missing).status_code == 403
    viewer = django_user_model.objects.create_user("viewer", password="x-synthetic-2")
    viewer.groups.add(Group.objects.get(name="auditor"))
    client.force_login(viewer)
    assert client.get(missing).status_code == 404


def test_a_rejected_lot_takes_no_further_files(client, people):
    lot = make_reagent(people, "RG-CLOSED")
    reagent_files.attach_certificate(
        actor=people["analyst"],
        reagent=lot,
        upload=SimpleUploadedFile("coa.pdf", b"first"),
        description="CoA",
        expected_revision=lot.revision,
    )
    lot.refresh_from_db()
    from laboratory import services

    services.reject_reagent(actor=people["analyst"], reagent=lot, reason="Bad")
    client.force_login(people["analyst"])
    url = reverse("laboratory:reagent_certificate_new", args=[lot.pk])
    response = client.get(url, follow=True)
    assert "A rejected or used-up lot takes no further files." in response.content.decode()
    assert url not in response.content.decode()


def test_a_file_failing_its_integrity_check_is_not_sent(client, people, monkeypatch):
    lot = make_reagent(people, "RG-BAD")
    stored = reagent_files.attach_certificate(
        actor=people["analyst"],
        reagent=lot,
        upload=SimpleUploadedFile("coa.pdf", b"original"),
        description="CoA",
        expected_revision=lot.revision,
    )

    def tampered(_):
        from django.core.exceptions import ValidationError

        raise ValidationError("The stored file failed its integrity check.")

    monkeypatch.setattr(reagent_files, "verified_content", tampered)
    client.force_login(people["auditor"])
    response = client.get(
        reverse("laboratory:reagent_certificate_download", args=[stored.pk]), follow=True
    )
    assert response.redirect_chain[-1][0] == reverse("laboratory:reagent_detail", args=[lot.pk])
    assert "The stored file failed its integrity check." in response.content.decode()


def test_the_history_names_the_person_who_opened_the_lot(client, people):
    from laboratory import services

    lot = make_reagent(people, "RG-HIST", in_use_days=5)
    services.open_reagent(
        actor=people["quality"], reagent=lot, opened_on=today(), expected_revision=lot.revision
    )
    client.force_login(people["auditor"])
    page = client.get(reverse("laboratory:reagent_detail", args=[lot.pk])).content.decode()
    history = page[page.index("Reagent opened") :]
    assert "quality" in history[:1200]
    assert f"→ {people['quality'].pk}<" not in history[:1200]
