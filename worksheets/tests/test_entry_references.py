"""Administrative plans and opaque record citations on free-form worksheet entries."""

import json
import subprocess
from datetime import date
from itertools import pairwise
from xml.etree import ElementTree

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone
from django.utils.html import escape

from analytical.models import AnalyticalTest
from core.models import AuditEvent, ElectronicSignature, PINCredential
from laboratory.models import ResourceUse
from quality.models import Lot
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from tests.test_lot_record_export import export, section, unpack
from tests.test_lot_record_export import released as released  # noqa: F401
from worksheets.models import REFERENCE_FIELDS, Entry
from worksheets.tests.test_records import signed, url
from worksheets.tests.test_services import add, authorize, sign, signatures, start

pytestmark = pytest.mark.django_db(transaction=True)

PLAN = {"planned_date": date(2032, 2, 29), "plan_reference": "SYN-PLAN-7"}
REGISTER = {"record_revision": "B-02", "source_register": "Synthetic register"}
STRUCTURE = REGISTER | {"structure_record_id": "SYN-STR-12"}
ARCHIVE = REGISTER | {"archive_record_id": "SYN-ARC-23"}


def test_plan_and_citation_sign_exact_authorship_without_changing_the_clock(integrated):
    sheet = start(integrated)
    assert sheet.sample_id is None
    before = timezone.now()
    row = add(sheet, 1, **PLAN, **STRUCTURE)
    sheet.refresh_from_db()
    submitted = sign(sheet, "submit")
    signature = signatures(sheet).get()
    assert before <= row.recorded_at <= signature.signed_at <= timezone.now()
    assert row.recorded_by == signature.signer == sheet.created_by
    assert row.planned_date == PLAN["planned_date"]
    assert not row.eligibility and not ResourceUse.objects.exists()
    [entry] = submitted.submission["entries"]
    assert entry["planned_date"] == "2032-02-29" and entry["plan_reference"] == "SYN-PLAN-7"
    assert entry["recorded_by"] == row.recorded_by_id
    assert entry["recorded_at"] == row.recorded_at.isoformat()
    assert {key: entry[key] for key in STRUCTURE} == STRUCTURE
    assert signature.content["submission"] == submitted.submission
    assert "archive_record_id" not in entry
    event = AuditEvent.objects.get(action="worksheet.entry_recorded")
    assert event.actor == row.recorded_by and event.after["planned_date"] == "2032-02-29"
    assert event.after["structure_record_id"] == "SYN-STR-12"
    assert not AnalyticalTest.objects.exists()


def test_plans_and_ids_must_be_complete_and_single_line_at_the_service(integrated):
    sheet = start(integrated)
    before = AuditEvent.objects.count()
    bad = [
        {"planned_date": PLAN["planned_date"]},
        {"plan_reference": "SYN-PLAN-1"},
        PLAN | {"plan_reference": "    "},
        PLAN | {"planned_date": timezone.now()},
        PLAN | {"planned_date": "2032-02-29"},
        REGISTER,
        ARCHIVE | {"source_register": ""},
        STRUCTURE | {"record_revision": "   "},
        STRUCTURE | ARCHIVE,
        STRUCTURE | {"structure_record_id": "X\nY"},
        ARCHIVE | {"archive_record_id": "ABC\x00DEF"},
        ARCHIVE | {"source_register": "A\u202eB"},
        STRUCTURE | {"record_revision": 3},
        ARCHIVE | {"source_register": "A" * 121},
        PLAN | {"plan_reference": "A" * 121},
        ARCHIVE | {"archive_record_id": "B" * 121},
        STRUCTURE | {"structure_record_id": "C" * 121},
        STRUCTURE | {"record_revision": "R" * 81},
        {"unknown_record": "unrecognized"},
    ]
    for values in bad:
        with pytest.raises(ValidationError):
            add(sheet, 1, **values)
    sheet.refresh_from_db()
    assert sheet.revision == 1 and not sheet.entries.exists()
    assert AuditEvent.objects.count() == before
    accepted = add(
        sheet, 1, **(STRUCTURE | {"record_revision": " R7 ", "source_register": "A" * 120})
    )
    assert accepted.record_revision == "R7" and len(accepted.source_register) == 120


def test_database_guards_pairing_and_guided_format_and_preserves_each_entry(integrated):
    free = start(integrated)
    guided = start(integrated, authorize(integrated))
    for sheet, fields in (
        (free, {"plan_reference": "No day"}),
        (free, {"planned_date": PLAN["planned_date"]}),
        (free, REGISTER),
        (free, ARCHIVE | STRUCTURE),
        (free, ARCHIVE | {"source_register": " "}),
        (free, STRUCTURE | {"record_revision": ""}),
        (guided, PLAN),
        (guided, STRUCTURE),
        (guided, ARCHIVE),
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            Entry.objects.create(
                worksheet=sheet,
                worksheet_revision=2,
                number=1,
                note="Reference",
                recorded_by=sheet.created_by,
                eligibility={"qualification": integrated["qualification"].pk}
                if sheet == guided
                else {},
                **fields,
            )
    row = add(free, 1, **PLAN, **ARCHIVE)
    with pytest.raises(DatabaseError), transaction.atomic():
        Entry.objects.filter(pk=row.pk).update(record_revision="D")
    assert Entry.objects.count() == 1 and not guided.entries.exists()


def test_guided_steps_and_corrections_refuse_hidden_reference_fields(integrated, client):
    sheet = start(integrated, authorize(integrated))
    client.force_login(sheet.created_by)
    path = url("entry", sheet)
    fields = client.get(path).context["form"].fields
    assert not fields.keys() & set(REFERENCE_FIELDS)
    posted = {"expected_revision": 1, "number": 1, "note": "Synthetic"}
    for key in REFERENCE_FIELDS:
        assert client.post(path, posted | {key: ""}).status_code == 422
    with pytest.raises(ValidationError, match="free-form"):
        add(sheet, 1, **PLAN)
    assert not sheet.entries.exists()
    row = add(sheet, 1)
    sheet.refresh_from_db()
    path = url("correct", sheet, row)
    assert not client.get(path).context["form"].fields.keys() & set(REFERENCE_FIELDS)
    correction = posted | {"expected_revision": sheet.revision, "correction_reason": "New note"}
    assert client.post(path, correction | ARCHIVE).status_code == 422
    with pytest.raises(ValidationError, match="free-form"):
        add(sheet, 1, replaces=row.pk, correction_reason="New ID", **STRUCTURE)
    assert sheet.entries.count() == 1 and not ResourceUse.objects.exists()


def test_signed_return_accepts_a_reference_only_correction_and_keeps_the_original(integrated):
    users = integrated["people"]
    sheet = start(integrated)
    original = add(sheet, 1, **PLAN, **STRUCTURE)
    sheet.refresh_from_db()
    submitted = sign(sheet, "submit")
    returned = sign(submitted, "return", users["reviewer"])
    with pytest.raises(ValidationError, match="reason"):
        add(returned, 1, replaces=original.pk, record_revision="D")
    with pytest.raises(ValidationError, match="changes nothing"):
        add(
            returned,
            1,
            replaces=original.pk,
            record_revision=" B-02 ",
            correction_reason="No change",
        )
    with pytest.raises(ValidationError, match="changed"):
        add(
            returned,
            1,
            replaces=original.pk,
            record_revision="D",
            correction_reason="Revision",
            expected_revision=sheet.revision,
        )
    corrected = add(
        returned, 1, replaces=original.pk, record_revision="D", correction_reason="Revision"
    )
    assert corrected.note == original.note
    assert corrected.planned_date == original.planned_date
    assert corrected.structure_record_id == original.structure_record_id
    event = AuditEvent.objects.get(action="worksheet.entry_corrected")
    assert event.reason == "Revision" and event.actor == original.recorded_by
    assert event.before["record_revision"] == "B-02" and event.after["record_revision"] == "D"
    returned.refresh_from_db()
    second = sign(returned, "submit")
    final = sign(second, "review", users["reviewer"])
    first, last = final.submission["entries"]
    assert first == submitted.submission["entries"][0]
    assert last["record_revision"] == "D" and last["replaces"] == original.pk
    assert signatures(sheet).first().content["submission"] == submitted.submission
    original.refresh_from_db()
    assert (
        original.record_revision == "B-02"
        and original.recorded_at.isoformat() == first["recorded_at"]
    )


def test_forms_validate_date_pairing_and_empty_legacy_fields_before_saving(client, integrated):
    users = integrated["people"]
    sheet = start(integrated)
    path = url("entry", sheet)
    base = {"number": 1, "expected_revision": sheet.revision, "note": "Synthetic note"}
    client.force_login(sheet.created_by)
    body = client.get(path).content.decode()
    assert "Who can read this" in body and "Lot export" not in body
    assert "quality staff, auditors and administrators" in body
    for invalid in (
        PLAN | {"planned_date": "2031-02-29"},
        PLAN | {"planned_date": "2032-02-29T15:00:00"},
        PLAN | {"planned_date": "02/29/2032"},
        PLAN | {"plan_reference": ""},
        STRUCTURE | {"record_revision": ""},
        ARCHIVE | {"source_register": " "},
        ARCHIVE | {"source_register": ["First", "Second"]},
        STRUCTURE | {"structure_record_id": "REF\n7"},
        ARCHIVE | STRUCTURE,
    ):
        assert client.post(path, base | invalid).status_code == 422
    assert not Entry.objects.exists()
    assert client.post(path, base).url == url("detail", sheet)
    sheet.refresh_from_db()
    assert (
        client.post(
            path,
            dict(base, number=2, expected_revision=sheet.revision)
            | {key: "" for key in REFERENCE_FIELDS},
        ).status_code
        == 302
    )
    sheet.refresh_from_db()
    submission = sign(sheet, "submit").submission
    assert all(not set(row) & set(REFERENCE_FIELDS) for row in submission["entries"])
    client.force_login(users["reviewer"])
    assert client.post(path, base | ARCHIVE).status_code == 403


def test_opaque_citations_are_escaped_with_access_and_signer_checks(
    client, integrated, django_user_model
):
    users = integrated["people"]
    sheet = start(integrated)
    path = url("entry", sheet)
    base = {"number": 1, "expected_revision": sheet.revision, "note": "Synthetic note"}
    outsider = django_user_model.objects.create_user(username="synthetic_unassigned")
    client.force_login(outsider)
    assert client.get(url("detail", sheet)).status_code == 403
    assert client.post(path, base | ARCHIVE).status_code == 403
    with pytest.raises(PermissionDenied):
        add(sheet, 1, actor=users["reviewer"], **ARCHIVE)
    with pytest.raises(ValidationError, match="Only the analyst"):
        add(sheet, 1, actor=users["receiver"], **ARCHIVE)
    client.force_login(sheet.created_by)
    citation = {
        "structure_record_id": "SYN-<b>A&B</b>",
        "record_revision": "R<3",
        "source_register": 'List "A" & B',
    }
    assert client.post(path, base | citation | PLAN).url == url("detail", sheet)
    sheet.refresh_from_db()
    row = sheet.entries.get()
    form = client.get(url("correct", sheet, row)).context["form"]
    assert form["planned_date"].value() == PLAN["planned_date"]
    assert form["source_register"].value() == citation["source_register"]
    for route in ("detail", "submit", "cancel"):
        body = client.get(url(route, sheet)).content.decode()
        assert "2032-02-29" in body
        assert all(str(escape(value)) in body for value in citation.values())
        assert citation["structure_record_id"] not in body
    failed = signed(sheet.created_by, sheet, pin="incorrect")
    assert client.post(url("submit", sheet), failed).status_code == 422
    assert PINCredential.objects.get(user=sheet.created_by).failures == 1
    assert not signatures(sheet).exists()
    submitted = sign(sheet, "submit")
    assert client.get(url("review", sheet)).status_code == 403
    client.force_login(users["reviewer"])
    for route in ("review", "return"):
        response = client.get(url(route, submitted))
        assert response.status_code == 200
        assert str(escape(citation["structure_record_id"])) in response.content.decode()
    returned = sign(submitted, "return", users["reviewer"])
    client.force_login(sheet.created_by)
    change = dict(base, expected_revision=returned.revision, correction_reason="Former label")
    assert (
        client.post(url("correct", sheet, row), change | {"note": "Corrected note"}).status_code
        == 302
    )
    second = sheet.entries.latest("pk")
    assert second.structure_record_id == row.structure_record_id
    assert second.planned_date == row.planned_date
    sheet.refresh_from_db()
    clear = dict(
        change,
        expected_revision=sheet.revision,
        note=second.note,
        planned_date="",
        plan_reference="",
    )
    assert client.post(url("correct", sheet, second), clear).status_code == 302
    final = sheet.entries.latest("pk")
    assert final.structure_record_id == row.structure_record_id
    assert not final.planned_date and not final.plan_reference


def test_lot_export_contains_the_linked_citation_history_only(client, released):
    data = released
    users = data["people"]
    sample = data["test"].sample
    lot = Lot.objects.values().get(pk=data["lot"].pk)
    signatures_before = list(ElectronicSignature.objects.order_by("pk").values())
    version = data["report"].versions.get(number=1)
    pdf = bytes(version.pdf)
    standalone = start(data)
    add(standalone, 1, **STRUCTURE)
    linked = start(data, sample=sample)
    client.force_login(linked.created_by)
    body = client.get(url("entry", linked)).content.decode()
    assert "Lot export" in body and "includes all notes and references" in body
    original = add(linked, 1, **ARCHIVE, **PLAN)
    linked.refresh_from_db()
    correction = add(
        linked, 1, replaces=original.pk, record_revision="D", correction_reason="Revision"
    )
    linked.refresh_from_db()
    reviewed = sign(sign(linked, "submit"), "review", users["reviewer"])
    for role in ("auditor", "admin", "author", "receiver"):
        client.force_login(users[role])
        body = client.get(url("detail", reviewed)).content.decode()
        assert "SYN-ARC-23" in body and "2032-02-29" in body
    _, _, files = unpack(export(data))
    package = json.loads(files["record.json"])
    [saved] = section(package, "worksheets")["records"]
    assert saved["id"] == linked.pk
    rows = section(package, "worksheet_entries")["records"]
    assert [row["id"] for row in rows] == [original.pk, correction.pk]
    assert [row["fields"]["record_revision"] for row in rows] == ["B-02", "D"]
    assert rows[1]["fields"]["planned_date"] == "2032-02-29"
    assert rows[0]["fields"]["archive_record_id"] == "SYN-ARC-23"
    assert b"SYN-STR-12" not in files["record.json"]
    assert all(c["outcome"] == "intact" for c in package["checks"])
    assert (
        list(
            ElectronicSignature.objects.exclude(object_type__startswith="worksheets.")
            .order_by("pk")
            .values()
        )
        == signatures_before
    )
    version.refresh_from_db()
    assert bytes(version.pdf) == pdf
    assert Lot.objects.values().get(pk=data["lot"].pk) == lot


def test_printed_record_distinguishes_a_spacing_only_correction(released):
    """Poppler normalizes spaces in plain text. Measure the gaps on the actual pages."""
    # Both versions fit side by side in the narrow changes column.
    sheet = start(released, sample=released["test"].sample)
    first = add(sheet, 1, archive_record_id="BX  51", **REGISTER)
    sheet.refresh_from_db()
    add(
        sheet,
        1,
        replaces=first.pk,
        archive_record_id="BX 51",
        correction_reason="Correct spacing in the identifier",
    )
    sheet.refresh_from_db()
    reviewed = sign(sign(sheet, "submit"), "review", released["people"]["reviewer"])
    _, _, files = unpack(export(released))
    package = json.loads(files["record.json"])
    [saved] = section(package, "worksheets")["records"]
    assert saved["fields"]["submission"] == reviewed.submission
    assert [row["archive_record_id"] for row in reviewed.submission["entries"]] == [
        "BX  51",
        "BX 51",
    ]
    assert all(check["outcome"] == "intact" for check in package["checks"])

    xml = subprocess.run(
        ["pdftotext", "-bbox", "-", "-"], input=files["record.pdf"], capture_output=True, check=True
    ).stdout
    words = ElementTree.fromstring(xml).findall(".//{*}word")
    gaps = []
    for left, right in pairwise(words):
        if (left.text, right.text) == ("BX", "51"):
            assert float(left.attrib["yMin"]) == pytest.approx(float(right.attrib["yMin"]))
            gaps.append(float(right.attrib["xMin"]) - float(left.attrib["xMax"]))
    original, corrected, before, after = gaps
    assert original > corrected * 1.5 > 0
    assert before > after * 1.5 > 0


def test_legacy_retry_redisplays_the_previous_reference_after_invalid_correction(
    client, integrated
):
    sheet = start(integrated)
    original = add(sheet, 1, **PLAN, **ARCHIVE)
    sheet.refresh_from_db()
    path = url("correct", sheet, original)
    client.force_login(sheet.created_by)
    # An earlier version of the page sent none of the new optional fields.
    old_form = {"expected_revision": sheet.revision, "number": 1, "note": "Updated wording"}
    response = client.post(path, old_form)
    assert response.status_code == 422
    invalid = response.context["form"]
    assert "correction_reason" in invalid.errors and sheet.entries.count() == 1
    for key, value in (PLAN | ARCHIVE).items():
        assert str(invalid[key].value()) == str(value)
    latest_form = {key: invalid[key].value() or "" for key in REFERENCE_FIELDS}
    retry = dict(old_form, correction_reason="Correct the wording", **latest_form)
    assert client.post(path, retry).status_code == 302
    newer = sheet.entries.latest("pk")
    assert newer.replaces == original
    assert all(getattr(newer, key) == getattr(original, key) for key in REFERENCE_FIELDS)
    sheet.refresh_from_db()
    clear = dict(
        old_form,
        expected_revision=sheet.revision,
        correction_reason="This archive reference belongs on a separate entry",
        archive_record_id="",
        source_register="",
        record_revision="",
    )
    assert client.post(url("correct", sheet, newer), clear).status_code == 302
    sheet.refresh_from_db()
    first, amended, final = sign(sheet, "submit").submission["entries"]
    assert first["archive_record_id"] == amended["archive_record_id"] == "SYN-ARC-23"
    assert final["replaces"] == newer.pk and not set(ARCHIVE) & final.keys()
    assert final["plan_reference"] == "SYN-PLAN-7" and final["planned_date"] == "2032-02-29"
