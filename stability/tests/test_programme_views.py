"""One yearly calculation for the user-facing queues, the protocol and product review."""

import csv
import io
import zipfile
from datetime import date, timedelta
from html import unescape
from urllib.parse import urlencode

import pytest
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import dateformat, timezone

from core.models import AuditEvent
from planning import reminders
from stability import enrolment
from stability.models import NoProduction, ProductionFacts, Protocol
from stability.programme import programme
from stability.programme_views import line_url
from tests.overview_counts import assert_counts_open_their_rows
from trending import review

from .helpers import lot_of, make_lot
from .test_programme import BLISTER, BOTTLE, approve, place, start
from .test_programme import material as material

pytestmark = pytest.mark.django_db(transaction=True)


def page(client, url, query=None):
    response = client.get(url, query or {})
    assert response.status_code == 200
    return unescape(response.content.decode())


def test_protocol_editor_requires_explicit_positive_counts_and_one_material(
    client, people, material
):
    client.force_login(people["analyst"])
    url = reverse("stability:protocol_new")
    data = {
        "code": "SYN-DRAFT",
        "title": "Synthetic programme",
        "product": material.name,
        "document_ref": "SYN-DOC",
        "material": material.pk,
        "basis": "A prior annual review",
        "reason": "Synthetic protocol",
    }
    for value in ("", "Bottle", "Bottle = ", "Bottle = -1", "Bottle = 3.5", "Bottle=2\nbottle=1"):
        result = client.post(url, {**data, "annual_batches": value})
        assert result.status_code == 422 and not Protocol.objects.exists()
    assert (
        client.post(url, {**data, "material": "", "annual_batches": "Bottle = 2"}).status_code
        == 422
    )
    assert not Protocol.objects.exists()
    response = client.post(url, {**data, "annual_batches": "Bottle = 2\nBlister = 1"})
    assert response.status_code == 302
    draft = Protocol.objects.get()
    assert draft.material == material and draft.annual_batches[0] == {
        "type": "Bottle",
        "batches": 2,
    }
    assert "Bottle · 2" in page(client, response.url)
    client.force_login(people["quality"])
    approval = page(client, reverse("stability:protocol_approve", args=[draft.pk]))
    assert material.code in approval and "Blister · 1" in approval


def test_production_history_and_explicit_confirmation_are_quality_actions(client, people, material):
    protocol = approve(people, material)
    lot = make_lot(people)
    detail = reverse("quality:lot_detail", args=[lot.pk])
    record = reverse("stability:production", args=[lot.pk])
    line = programme().lines[1]
    confirmation = line_url(line, "no_production")
    data = {
        "year": line.year,
        "packaging": ["Bottle"],
        "basis": "SYN-BATCH-A",
        "reason": "Checked annual register",
        "expected_revision": lot.revision,
    }
    client.force_login(people["auditor"])
    assert "Record production facts" not in page(client, detail)
    assert "Confirm no production" not in page(client, line_url(line))
    for method in (client.get, client.post):
        assert method(record, data).status_code == 403
        assert method(confirmation, {"reason": "No production"}).status_code == 403
    assert not ProductionFacts.objects.exists() and not NoProduction.objects.exists()
    client.force_login(people["quality"])
    assert record in page(client, detail)
    assert record in page(client, reverse("stability:protocol_detail", args=[protocol.pk]))
    assert client.post(confirmation, {"reason": " "}).status_code == 422
    assert not NoProduction.objects.exists()
    response = client.post(confirmation, {"reason": "No blister production in register"})
    assert response.url == line_url(line)
    assert "No blister production in register" in page(client, response.url)
    assert client.post(record, {**data, "packaging": ["Other"]}).status_code == 422
    assert not ProductionFacts.objects.exists()
    assert client.post(record, data).url == detail
    assert "Correct production facts" in page(client, detail)
    assert "production facts changed" in client.post(record, data).content.decode()
    original = ProductionFacts.objects.get()
    corrected = {
        **data,
        "expected_id": original.pk,
        "packaging": ["Blister"],
        "year": "",
        "manufactured_on": timezone.localdate().isoformat(),
        "basis": "SYN-BATCH-B",
        "reason": "A different packaging was transcribed",
    }
    assert client.post(record, corrected).url == detail
    assert enrolment.on_lot(lot)["current"].corrects == original
    assert programme().lines[1].status == "Due"
    assert client.post(confirmation, {"reason": "Invalid"}).url == line_url(line)
    assert NoProduction.objects.count() == 1
    reopened = page(client, line_url(line))
    assert "Superseded" in reopened and "No blister production in register" in reopened
    client.force_login(people["auditor"])
    html = page(client, detail)
    assert all(value in html for value in ("SYN-BATCH-A", "SYN-BATCH-B", "Production history"))
    assert html.index(data["reason"], html.index("Production history")) < html.rindex(
        corrected["reason"]
    )


def test_correction_still_selects_the_approved_packaging_after_a_capitalisation_change(
    client, people, material
):
    first = approve(people, material)
    lot = make_lot(people)
    place(people, first, lot)
    approve(people, material, lines=[{"type": "BOTTLE", "batches": 1}])
    client.force_login(people["quality"])
    response = client.get(reverse("stability:production", args=[lot.pk]))
    assert response.context["form"].initial["packaging"] == ["BOTTLE"]
    assert programme().lines[0].candidates[0][0] == lot


def test_overview_queue_reminders_candidates_and_study_prefill_agree(client, people, material):
    today = timezone.localdate()
    protocol = approve(people, material, year=today.year - 1)
    first, later = make_lot(people), make_lot(people, "SYN-LATER")
    place(people, protocol, first, year=today.year - 1)
    place(people, protocol, later, packaging=["Blister"])
    mismatch = start(people, protocol, later, packaging="Bottle")
    overdue = programme().lines[2]
    due = programme().lines[1]
    client.force_login(people["quality"])
    overview = reverse("stability:overview")
    counts = assert_counts_open_their_rows(client, overview)
    assert counts["Yearly enrolment due"] == 2
    found = reminders.reminders(today, 0, kind="enrolment", user=people["quality"])
    assert [(row.status, row.on, row.href) for row in found] == [
        ("Overdue", date(today.year - 1, 12, 31), line_url(overdue)),
        ("Due", today, line_url(due)),
    ]
    assert mismatch.identifier in page(client, overview)
    html = page(client, line_url(due))
    assert first.number not in html and later.number in html
    new = reverse("stability:study_new")
    query = {"protocol": protocol.pk, "lot": later.pk, "packaging": "Blister"}
    assert new + "?" + urlencode(query) in html
    response = client.get(new, query)
    form = response.context["form"]
    assert form.initial == {key: str(value) for key, value in query.items()}
    assert set(dict(form.fields["packaging"].choices)) == {"", "Bottle", "Blister"}
    assert later.number in response.content.decode()
    assert (
        client.get(reverse("stability:enrolment", args=[protocol.pk, today.year, 3])).status_code
        == 404
    )
    client.force_login(people["auditor"])
    assert new not in page(client, line_url(due))


def test_auditor_reads_and_exports_the_yearly_summary_with_its_exclusions(client, people, material):
    today = timezone.localdate()
    year = today.year - 1
    protocol = approve(people, material, year=year)
    lot = lot_of(people, material)
    place(people, protocol, lot, year=year)
    late = start(people, protocol, lot)
    extra = start(people, protocol, lot, "SYN-EXTRA", additional_reason="recovery")
    actor = people["auditor"]
    begin = date(year, 3, 10)
    end = date(year, 3, 20)
    client.force_login(actor)
    html = page(
        client,
        reverse("trending:product_review"),
        {
            "material": material.pk,
            "start": begin.isoformat(),
            "end": end.isoformat(),
        },
    )
    assert all(
        value in html
        for value in (
            "stability-enrolment.csv",
            late.identifier,
            extra.identifier,
            lot.number,
            "Late start",
            "Additional study · Recovery",
            "1 of 1",
        )
    )
    table = review.read(material, begin, end).table("enrolment")
    assert [(row["packaging"], row["counted"], row["year"]) for row in table.rows] == [
        ("Bottle", 1, year),
        ("Bottle", 1, year),
        ("Blister", 0, year),
    ]
    assert table.rows[0]["late"] == "Yes" and table.rows[0]["explanation"] == "Counts"
    assert table.rows[0]["state"] == late.get_state_display()
    assert table.rows[1]["additional"] == "Recovery"
    package = review.export_review(
        actor=actor,
        material_pk=material.pk,
        start=begin,
        end=end,
        purpose="Synthetic annual review",
    )
    with package.file as source, zipfile.ZipFile(source) as archive:
        member = next(
            name for name in archive.namelist() if name.endswith("/stability-enrolment.csv")
        )
        content = archive.read(member).decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(content)))
    assert [row["Study"] for row in rows] == [late.identifier, extra.identifier, ""]
    assert rows[0]["Late start"] == "Yes"
    assert rows[1]["Additional study reason"] == "Recovery"
    assert rows[2]["Line status"] == "No eligible lots recorded"
    assert AuditEvent.objects.filter(action=review.EXPORT_ACTION, actor=actor).exists()


def test_more_lots_and_studies_do_not_add_programme_or_summary_queries(people, material):
    today = timezone.localdate()
    protocol = approve(people, material)

    def add(index):
        lot = make_lot(people, f"SYN-MANY-{index}")
        place(people, protocol, lot)
        start(people, protocol, lot, f"SYN-STUDY-{index}")

    def count(size):
        with CaptureQueriesContext(connection) as reading:
            lines = programme().lines
            assert lines[0].total == len(lines[0].candidates) == size
            for line in lines:
                for record in line.studies:
                    assert record.study.protocol.identifier and record.study.lot.number
        with CaptureQueriesContext(connection) as summary:
            assert review.read(material, today, today).table("enrolment").count == size + 1
        return len(reading), len(summary)

    add(0)
    single = count(1)
    for index in range(1, 12):
        add(index)
    assert count(12) == single
    assert single[0] <= 10


def test_the_yearly_export_retains_records_outside_a_replacement_packaging_rule(
    people, material, client
):
    today = timezone.localdate()
    first = approve(people, material)
    lot = make_lot(people)
    place(people, first, lot)
    study = start(people, first, lot)
    approve(people, material, lines=[{"type": "Blister", "batches": 1}])
    client.force_login(people["auditor"])
    html = page(
        client,
        reverse("trending:product_review"),
        {
            "material": material.pk,
            "start": today.isoformat(),
            "end": today.isoformat(),
        },
    )
    assert study.identifier in html and "No yearly rule" in html
    table = review.read(material, today, today).table("enrolment")
    assert table.rows[0]["packaging"] == "Blister" and table.rows[0]["counted"] == 0
    assert table.rows[1]["packaging"] == "Bottle" and table.rows[1]["study"] == study.identifier
    assert table.rows[1]["status"] == "Outside a yearly rule"


@pytest.mark.parametrize("exact", [False, True], ids=["year", "date"])
def test_a_start_before_corrected_manufacture_no_longer_meets_the_rule(
    people, material, client, exact
):
    today = timezone.localdate()
    version = approve(people, material, year=today.year - 2, lines=[BOTTLE])
    lot = make_lot(people)
    first = place(people, version, lot, year=today.year - 2)
    beginning = date(today.year - 1, 1, 15)
    study = start(people, version, lot, start_date=beginning)
    before = programme().lines[-1]
    assert before.total == 1 and before.studies[0].late
    manufactured = beginning + timedelta(days=1) if exact else None
    year = manufactured.year if manufactured else today.year
    place(
        people,
        version,
        lot,
        year=year,
        manufactured_on=manufactured,
        expected_id=first.pk,
        basis="SYN-CORRECTION",
        reason="Transposed year in the register",
    )
    line = next(row for row in programme().lines if row.year == year)
    [placement] = line.studies
    assert placement.study == study and line.total == 0 and line.outstanding == 1
    assert placement.issue == "Time zero precedes the recorded manufacture date or year"
    assert line.status == ("Overdue" if exact else "Due")
    client.force_login(people["quality"])
    assert placement.issue in page(client, line_url(line))
    begin = date(year, 1, 1)
    [row] = review.read(material, begin, begin).table("enrolment").rows
    assert row["counted"] == 0 and row["explanation"] == placement.issue
    assert len(reminders.reminders(today, 0, kind="enrolment", user=people["quality"])) == 1
    # A real later start can satisfy the same line without erasing the discrepancy.
    start(people, version, lot, "SYN-LATER", start_date=manufactured or today)
    updated = next(row for row in programme().lines if row.year == year)
    assert updated.total == 1 and updated.studies[0].issue == placement.issue
    assert updated.studies[1].explanation == "Counts"


def test_a_submitted_protocol_limits_the_choices_before_the_start(client, people, material):
    from stability.models import Study

    approve(people, material, lines=[BOTTLE], code="SYN-BOTTLE")
    selected = approve(people, material, lines=[BLISTER], code="SYN-BLISTER")
    lot = lot_of(people, material)
    client.force_login(people["analyst"])
    url = reverse("stability:study_new")
    values = {
        "identifier": "SYN-CHECK",
        "protocol": selected.pk,
        "lot": lot.pk,
        "packaging": "Bottle",
        "container_closure": "Synthetic closure",
        "start_date": timezone.localdate().isoformat(),
        "reason": "Synthetic study",
    }
    invalid = client.post(url, values)
    assert invalid.status_code == 422 and not Study.objects.exists()
    form = invalid.context["form"]
    assert "packaging" in form.errors
    assert set(dict(form.fields["packaging"].choices)) == {"", "Blister"}
    ok = client.post(url, {**values, "packaging": "Blister"})
    assert ok.status_code == 302 and Study.objects.get().packaging == "Blister"


def test_study_list_distinguishes_repeated_and_additional_starts(client, people, material):
    protocol = approve(people, material)
    lot = make_lot(people)
    ordinary = start(people, protocol, lot)
    extra = start(people, protocol, lot, "SYN-REPROCESS", additional_reason="reprocessing")
    client.force_login(people["auditor"])
    url = reverse("stability:study_list")
    studies = page(client, url)
    assert "One study per approved protocol" not in studies
    assert "Yearly programmes allow repeat studies" in studies
    for study in (ordinary, extra):
        assert reverse("stability:study_detail", args=[study.pk]) in studies
    assert studies.count("Primary packaging: Bottle") == 2
    assert "Additional study: Reprocessing" in studies
    filtered = page(client, url, {"q": ordinary.identifier})
    assert "Primary packaging: Bottle" in filtered
    assert "Additional study: Reprocessing" not in filtered
    assert reverse("stability:study_detail", args=[extra.pk]) not in filtered


@override_settings(DISPLAY_DATE_FORMAT="month-day-year")
def test_yearly_dates_follow_the_study_and_lot_but_a_year_remains_a_year(client, people, material):
    today = timezone.localdate()
    protocol = approve(people, material)
    lot, undated = make_lot(people), make_lot(people, "SYN-YEAR-ONLY")
    recorded = place(people, protocol, lot, manufactured_on=today)
    year_only = place(people, protocol, undated)
    study = start(people, protocol, lot)
    client.force_login(people["quality"])
    full_day = dateformat.format(today, "M j, Y")
    calendar = f'<time datetime="{today.isoformat()}">{full_day}</time>'
    detail = page(client, reverse("quality:lot_detail", args=[lot.pk]))
    assert calendar in detail.split('id="production-heading"', 1)[1].split("</dl>", 1)[0]
    assert (
        full_day in detail.split('id="production-history-heading"', 1)[1].split("</section>", 1)[0]
    )
    protocol_page = page(client, reverse("stability:protocol_detail", args=[protocol.pk]))
    assert protocol_page.count(calendar) >= 2
    enrolment_page = page(client, line_url(programme().lines[0]))
    assert enrolment_page.count(calendar) >= 3
    assert undated.number in enrolment_page
    assert str(today.year) in enrolment_page.partition(undated.number)[2].partition("</tr>")[0]
    assert calendar not in enrolment_page.partition(undated.number)[2].partition("</tr>")[0]
    corrections = page(client, reverse("stability:production", args=[lot.pk]))
    assert f'value="{today.isoformat()}"' in corrections
    for obj in (recorded, year_only, study):
        obj.refresh_from_db()
    assert recorded.manufactured_on == study.start_date == today
    assert year_only.manufactured_on is None and year_only.year == today.year
