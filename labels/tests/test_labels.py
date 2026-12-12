"""What each label carries, the PDF printed for it, and who may print it.

A label repeats only what its record holds when it is printed; printing changes nothing and
records nothing. That the QR code reads back as the identifier was checked when the feature was
built by decoding rendered labels at 203 and 300 dpi with an independent decoder; here the
symbol is segno's.
"""

import shutil
import subprocess
from datetime import timedelta
from decimal import Decimal

import pytest
import segno
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from core.models import AuditEvent
from core.people import person
from labels import kinds, render
from labels.layout import layout, parse
from laboratory import services as laboratory
from laboratory.models import ReagentLot
from laboratory.tests.helpers import (
    accept_new_calibration,
    make_equipment,
    make_lot,
    make_reagent,
    make_sample,
    make_solution,
)
from stability import services as stability
from stability.models import ReserveSample

pytestmark = pytest.mark.django_db(transaction=True)

READERS = ("analyst", "reviewer", "quality", "auditor", "admin")


def lines(label):
    return dict(label.lines)


def location(people, code="FRIDGE-LB-1", equipment=None):
    return stability.record_location(
        actor=people["analyst"],
        reason="Synthetic register",
        code=code,
        name=f"Synthetic refrigerator {code}",
        condition="2–8 °C",
        equipment=equipment,
    )


def reserve(people, lot, at):
    return stability.record_reserve(
        actor=people["analyst"],
        lot=lot,
        identifier="RES-LB-1",
        container_description="Full synthetic package",
        location=at,
        quantity="25",
        test_quantity="10",
        quantity_unit="g",
        minimum_multiple="2",
        retained_on=timezone.localdate(),
        reason="Synthetic reserve",
    )


def test_a_purchased_reagent_lot_carries_its_supplier_dates_and_storage(people):
    today = timezone.localdate()
    lot = make_reagent(people, "RG-LB-1", in_use_days=30)
    lot = laboratory.open_reagent(
        actor=people["analyst"], reagent=lot, opened_on=today, expected_revision=lot.revision
    )
    label = kinds.reagent_label(lot)
    assert (label.title, label.identifier) == ("Reagent", "RG-LB-1")
    assert lines(label) == {
        "Name": "Synthetic buffer",
        "Lot": "SUP-1",
        "Supplier": lot.registered_supplier.name,
        "Received": (today - timedelta(days=5)).isoformat(),
        "Opened": today.isoformat(),
        "Expiry": (today + timedelta(days=120)).isoformat(),
        "Use until": (today + timedelta(days=29)).isoformat(),
        "Storage": "15–25 °C",
    }


def test_an_unopened_reagent_lot_prints_no_opening_and_no_other_last_day(people):
    label = kinds.reagent_label(make_reagent(people, "RG-LB-2"))
    assert "Opened" not in lines(label) and "Use until" not in lines(label)
    assert "Status" not in lines(label)  # released: nothing stands in the way of its use


def test_a_lot_not_to_be_used_says_why_on_its_label(people):
    waiting = make_reagent(people, "RG-LB-9", release=False)
    assert lines(kinds.reagent_label(waiting))["Status"] == "Awaiting release"
    used = make_reagent(people, "RG-LB-10")
    used = laboratory.use_up_reagent(
        actor=people["analyst"], reagent=used, expected_revision=used.revision, reason="Empty"
    )
    assert lines(kinds.reagent_label(used))["Status"] == "Used up"


def test_a_reference_standard_carries_its_assigned_purity(people):
    lot = make_reagent(
        people,
        "STD-LB-1",
        kind="reference_standard",
        name="Synthetic standard",
        assigned_purity=Decimal("99.50"),
        purity_unit="% w/w",
    )
    label = kinds.reagent_label(lot)
    assert label.title == "Reference standard"
    assert lines(label)["Purity"] == "99.5 % w/w"


def test_a_volumetric_solution_carries_who_prepared_it_and_its_factor_in_force(people):
    today = timezone.localdate()
    parent = make_reagent(people, "RG-LB-3")
    solution = make_solution(people, "VS-LB-1", parent=parent, volumetric=True, release=False)
    assert "Factor" not in lines(kinds.reagent_label(solution))
    laboratory.record_standardization(
        actor=people["analyst"],
        reagent=solution,
        standardized_on=today,
        factor=Decimal("1.0023"),
        note="Against synthetic potassium hydrogen phthalate",
        expected_revision=solution.revision,
    )
    label = kinds.reagent_label(ReagentLot.objects.get(pk=solution.pk))
    assert label.title == "Volumetric solution"
    found = lines(label)
    assert found["Prepared"] == today.isoformat()
    assert found["Recorded by"] == person(people["analyst"])
    assert found["Factor"] == f"1.0023 · {today.isoformat()}"
    assert "Supplier" not in found and "Received" not in found


def test_equipment_carries_its_calibration_status_and_due_date(people):
    item = make_equipment(people, "BAL-LB-1", requires_qualification=False)
    found = lines(kinds.equipment_label(item))
    # The helper calibrates an hour ago: in the first hour of a day that is the day before.
    performed = item.calibrations.get().performed_at
    assert found["Calibrated"] == timezone.localdate(performed).isoformat()
    assert found["Due"] == (timezone.localdate() + timedelta(days=90)).isoformat()
    assert "Status" not in found

    # A failed calibration takes the instrument out of service.
    accept_new_calibration(people, item, outcome="fail", accept=False, performed_hours_ago=0)
    item.refresh_from_db()
    found = lines(kinds.equipment_label(item))
    assert found["Calibration"] == f"failed {timezone.localdate().isoformat()}"
    assert found["Status"] == "Out of service"
    assert "Due" not in found


def test_equipment_without_an_accepted_calibration_says_so(people):
    item = make_equipment(people, "BAL-LB-2", ready=False)
    found = lines(kinds.equipment_label(item))
    assert found["Calibration"] == "none accepted"
    assert {"Calibrated", "Due"}.isdisjoint(found)
    # A passing calibration not yet accepted does not count either (equipment_eligibility).
    accept_new_calibration(people, item, accept=False)
    assert lines(kinds.equipment_label(item))["Calibration"] == "none accepted"


def test_a_storage_location_and_a_reserve_carry_their_condition(people):
    fridge = make_equipment(people, "FR-LB-1", requires_qualification=False)
    at = location(people, equipment=fridge)
    assert lines(kinds.location_label(at)) == {
        "Name": "Synthetic refrigerator FRIDGE-LB-1",
        "Condition": "2–8 °C",
        "Equipment": "FR-LB-1",
    }
    kept = reserve(people, make_lot(people, "SYN-LOT-LB-1"), at)
    label = kinds.reserve_label(kept)
    assert "Status" not in lines(label)
    assert (label.title, label.identifier) == ("Reserve sample", "RES-LB-1")
    assert lines(label) == {
        "Material": "Synthetic powder",
        "Lot": "SYN-LOT-LB-1",
        "Container": "Full synthetic package",
        "Quantity": "25 g",
        "Retained": timezone.localdate().isoformat(),
        "Storage": "2–8 °C",
    }

    # Moved to a cabinet, it carries the cabinet's condition; the location left can be retired.
    cabinet = stability.record_location(
        actor=people["analyst"],
        reason="Synthetic register",
        code="CAB-LB-1",
        name="Synthetic cabinet",
        condition="15–25 °C",
    )
    stability.move_reserve(
        actor=people["analyst"], reserve=kept, to_location=cabinet, reason="Move"
    )
    assert (
        lines(kinds.reserve_label(ReserveSample.objects.get(pk=kept.pk)))["Storage"] == "15–25 °C"
    )
    at = stability.retire_location(
        actor=people["quality"], location=at, expected_revision=at.revision, reason="Defrosted"
    )
    assert lines(kinds.location_label(at))["Status"] == "Retired"


def test_a_sample_without_a_sampling_record_prints_when_it_was_collected(people):
    taken = timezone.now() - timedelta(hours=2)
    sample = make_sample(people, reference="SYN-S-LB-1", collected_at=taken)
    label = kinds.sample_label(sample)
    assert (label.title, label.identifier) == ("Sample", "SYN-S-LB-1")
    assert lines(label) == {
        "Material": "Synthetic powder",
        "Lot": sample.lot.number,
        "Collected": timezone.localtime(taken).strftime("%Y-%m-%d %H:%M"),
    }


def test_the_label_is_one_page_of_the_label_stock_at_the_largest_size_that_fits(people, settings):
    lot = make_reagent(people, "RG-LB-4", storage_condition="2–8 °C, protected from light")
    label = kinds.reagent_label(lot)
    settings.LABEL_SIZE = "57x32"
    fitted, document = render.fit(label)
    assert len(document.pages) == 1
    page = document.pages[0]
    assert round(page.width * 25.4 / 96, 1) == 57.0 and round(page.height * 25.4 / 96, 1) == 32.0
    bigger = fitted.font + Decimal("0.25")
    if bigger <= Decimal("9"):
        larger = render.render_document(render.markup(label, layout(parse("57x32"), bigger)))
        assert len(larger.pages) > 1
    settings.LABEL_SIZE = "102x51"
    wide, _document = render.fit(label)
    assert wide.font > fitted.font


def test_a_label_that_does_not_fit_even_in_the_smallest_text_is_refused(people, client, settings):
    lot = make_reagent(
        people,
        "RG-LB-5",
        name="Synthetic buffer with a name long enough to need several lines on a small label",
        storage_condition="2–8 °C, protected from light, kept upright, away from oxidizers",
    )
    settings.LABEL_SIZE = "30x15"
    with pytest.raises(render.LabelTooSmall, match="30 × 15 mm"):
        render.fit(kinds.reagent_label(lot))
    client.force_login(people["analyst"])
    response = client.get(reverse("labels:label", args=["reagent", lot.pk]), follow=True)
    assert response.redirect_chain[-1][0] == reverse("laboratory:reagent_detail", args=[lot.pk])
    assert "The label could not be printed." in response.content.decode()


def test_the_qr_code_holds_exactly_the_identifier():
    markup = str(render.qr_svg(render.qr_code("RG-LB-1")))
    assert markup.startswith("<svg") and "RG-LB-1" not in markup
    expected = segno.make("RG-LB-1", error="m", micro=False)
    assert markup == expected.svg_inline(
        scale=1, dark="#000", light="#fff", border=4, svgclass="qr", lineclass=None, omitsize=True
    )
    assert expected.error in ("M", "Q", "H") and not expected.is_micro


@pytest.mark.parametrize("role", READERS)
def test_every_reader_prints_a_label_and_nothing_is_recorded(people, client, role):
    lot = make_reagent(people, "RG-LB-6")
    events = AuditEvent.objects.count()
    client.force_login(people[role])
    response = client.get(reverse("labels:label", args=["reagent", lot.pk]))
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert response["Content-Disposition"] == 'inline; filename="label-RG-LB-6.pdf"'
    assert response["Cache-Control"] == "no-store, private"
    assert response.content.startswith(b"%PDF-")
    assert AuditEvent.objects.count() == events


def test_the_pdf_prints_the_label_text(people, client):
    if not shutil.which("pdftotext"):
        pytest.skip("pdftotext (poppler) is not installed")
    sample = make_sample(people, reference="SYN-S-LB-2")
    client.force_login(people["analyst"])
    data = client.get(reverse("labels:label", args=["sample", sample.pk])).content
    text = " ".join(
        subprocess.run(["pdftotext", "-", "-"], input=data, capture_output=True, check=True)
        .stdout.decode()
        .split()
    )
    for words in ("Sample", "SYN-S-LB-2", "Material Synthetic powder", sample.lot.number):
        assert words in text


def test_a_label_needs_a_signed_in_reader(people, client):
    lot = make_reagent(people, "RG-LB-7")
    url = reverse("labels:label", args=["reagent", lot.pk])
    assert client.get(url).status_code == 302
    nobody = get_user_model().objects.create_user("no-role-lb", password="synthetic-pw-1")
    client.force_login(nobody)
    assert client.get(url).status_code == 403
    client.force_login(people["analyst"])
    assert client.post(url).status_code == 405
    assert client.get(reverse("labels:label", args=["lot", lot.pk])).status_code == 404
    assert client.get(reverse("labels:label", args=["reagent", lot.pk + 999])).status_code == 404


def test_each_record_page_offers_its_label(people, client):
    item = make_equipment(people, "BAL-LB-3", requires_qualification=False)
    at = location(people, "FRIDGE-LB-2")
    lot = make_lot(people, "SYN-LOT-LB-2")
    kept = reserve(people, lot, at)
    reagent = make_reagent(people, "RG-LB-8")
    sample = make_sample(people, lot=lot, reference="SYN-S-LB-3")
    pages = [
        ("laboratory:equipment_detail", item, "equipment"),
        ("stability:location_detail", at, "location"),
        ("stability:reserve_detail", kept, "reserve"),
        ("laboratory:reagent_detail", reagent, "reagent"),
        ("sampling:sample_detail", sample, "sample"),
    ]
    client.force_login(people["auditor"])
    for page, record, kind in pages:
        html = client.get(reverse(page, args=[record.pk])).content.decode()
        assert reverse("labels:label", args=[kind, record.pk]) in html, page
        assert "Print label" in html, page


def test_a_code_too_dense_for_the_stock_is_refused():
    long = kinds.Label("Sample", "S" * 150, (("Lot", "SYN-LOT-LB-9"),))
    with pytest.raises(render.LabelTooSmall, match="code of S+ would print too small"):
        render.fit(long, parse("30x15"))
    _fitted, document = render.fit(long, parse("57x32"))
    assert len(document.pages) == 1


def test_a_label_that_cannot_be_printed_returns_to_the_record_with_why(
    people, client, settings, monkeypatch
):
    lot = make_reagent(people, "RG-LB-11")
    url = reverse("labels:label", args=["reagent", lot.pk])
    record = reverse("laboratory:reagent_detail", args=[lot.pk])
    client.force_login(people["reviewer"])

    settings.LABEL_SIZE = "A4"
    response = client.get(url, follow=True)
    assert response.redirect_chain[-1][0] == record
    assert "LABEL_SIZE is the label stock" in response.content.decode()

    settings.LABEL_SIZE = "57x32"

    def broken(*args, **kwargs):
        raise OSError("synthetic renderer failure")

    monkeypatch.setattr(render, "render_document", broken)
    response = client.get(url, follow=True)
    assert response.redirect_chain[-1][0] == record
    assert "synthetic renderer failure" in response.content.decode()
