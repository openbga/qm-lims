"""The cited revision stays with the site's exact notation and supplied checksum."""

import hashlib
import json
import subprocess

import pytest
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.utils.html import escape

from core.models import AuditEvent
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from tests.test_lot_record_export import export, section, unpack
from tests.test_lot_record_export import released as released  # noqa: F401
from worksheets.models import Entry
from worksheets.tests.test_entry_references import ARCHIVE, STRUCTURE
from worksheets.tests.test_records import url
from worksheets.tests.test_services import add, authorize, sign, signatures, start

pytestmark = pytest.mark.django_db(transaction=True)

DIGEST = hashlib.sha256(b"Synthetic register copy").hexdigest().upper()
OTHER = hashlib.sha256(b"Synthetic register copy.").hexdigest()
TEXT = "SYN  <x> & [Token-A] / a"
COPY = {
    "structure_format": "Synthetic  format",
    "structure_text": TEXT,
    "record_sha256": DIGEST,
}
CITED = STRUCTURE | COPY


def test_copied_details_are_optional_and_only_belong_to_a_specific_revision(integrated):
    sheet = start(integrated)
    before = AuditEvent.objects.count()
    for fields in (
        COPY,
        ARCHIVE | COPY,
        STRUCTURE | {"structure_text": TEXT},
        STRUCTURE | {"structure_format": "Synthetic"},
        CITED | {"structure_text": "  "},
        CITED | {"structure_text": " " + TEXT},
        CITED | {"structure_text": TEXT + " "},
        CITED | {"structure_text": "X\nY"},
        CITED | {"structure_text": "X\u202eY"},
        CITED | {"structure_text": "Y" * 2001},
        CITED | {"structure_format": "site "},
        CITED | {"structure_format": "Y" * 81},
        CITED | {"record_sha256": "z" * 64},
        CITED | {"record_sha256": 123},
        CITED | {"record_sha256": DIGEST[:-1]},
        CITED | {"record_sha256": DIGEST + " "},
        CITED | {"record_sha256": DIGEST + "\n"},
        {"record_sha256": DIGEST},
    ):
        with pytest.raises(ValidationError):
            add(sheet, 1, **fields)
    sheet.refresh_from_db()
    assert sheet.revision == 1 and not sheet.entries.exists()
    assert AuditEvent.objects.count() == before
    row = add(sheet, 1, **STRUCTURE, structure_text="x" * 2000, structure_format="F" * 80)
    assert len(row.structure_text) == 2000 and not row.record_sha256
    sheet.refresh_from_db()
    row = add(sheet, 2, **ARCHIVE, record_sha256=OTHER)
    assert row.record_sha256 == OTHER and not row.structure_text


def test_database_rejects_mismatched_copies_and_preserves_saved_evidence(integrated):
    sheet = start(integrated)
    guided = start(integrated, authorize(integrated))
    for target, fields in (
        (sheet, COPY),
        (sheet, ARCHIVE | COPY),
        (sheet, STRUCTURE | {"structure_format": "X"}),
        (sheet, STRUCTURE | {"structure_text": "X"}),
        (sheet, CITED | {"structure_text": " "}),
        (sheet, {"record_sha256": DIGEST}),
        (sheet, ARCHIVE | {"record_sha256": "G" * 64}),
        (sheet, CITED | {"record_sha256": "ab"}),
        (guided, CITED),
        (guided, ARCHIVE | {"record_sha256": DIGEST}),
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            Entry.objects.create(
                worksheet=target,
                number=1,
                worksheet_revision=2,
                note="Synthetic",
                recorded_by=target.created_by,
                eligibility={"qualification": integrated["qualification"].pk}
                if target == guided
                else {},
                **fields,
            )
    original = add(sheet, 1, **CITED)
    for key in COPY:
        with pytest.raises(DatabaseError), transaction.atomic():
            Entry.objects.filter(pk=original.pk).update(**{key: ""})
    original.refresh_from_db()
    assert {key: getattr(original, key) for key in COPY} == COPY


def test_a_change_of_citation_never_silently_carries_the_last_copy(integrated):
    sheet = start(integrated)
    first = add(sheet, 1, **CITED)
    sheet.refresh_from_db()
    submitted = sign(sheet, "submit")
    old = signatures(sheet).get()
    assert {k: old.content["submission"]["entries"][0][k] for k in CITED} == CITED
    reviewer = integrated["people"]["reviewer"]
    returned = sign(submitted, "return", reviewer)
    base = {"replaces": first.pk, "correction_reason": "Correct the source"}
    for update in (
        {"record_revision": "D"},
        {"record_revision": "D", "retain_copy": "true"},
        {"source_register": "New", "record_sha256": OTHER},
        {"structure_record_id": "New", "structure_text": "New"},
        {"structure_format": "Revised"},
        {"record_revision": "D", "structure_text": "New", "record_sha256": DIGEST.lower()},
    ):
        with pytest.raises(ValidationError):
            add(returned, 1, **base, **update)
    assert returned.entries.count() == 1
    assert not AuditEvent.objects.filter(action="worksheet.entry_corrected").exists()
    second = add(returned, 1, **base, record_revision="D", retain_copy=True)
    returned.refresh_from_db()
    third = add(
        returned,
        1,
        replaces=second.pk,
        correction_reason="Replace both details",
        record_revision="E",
        structure_text="Different",
        record_sha256=OTHER,
    )
    returned.refresh_from_db()
    add(
        returned,
        1,
        replaces=third.pk,
        correction_reason="Remove the optional copy",
        structure_format="",
        structure_text="",
        record_sha256="",
    )
    returned.refresh_from_db()
    reviewed = sign(sign(returned, "submit"), "review", reviewer)
    one, two, three, four = reviewed.submission["entries"]
    assert one == submitted.submission["entries"][0]
    assert two["record_revision"] == "D" and {k: two[k] for k in COPY} == COPY
    assert three["structure_text"] == "Different" and three["record_sha256"] == OTHER
    assert not four.keys() & COPY.keys() and four["record_revision"] == "E"
    assert four["replaces"] == third.pk and three["replaces"] == second.pk
    assert signatures(sheet).get(pk=old.pk).content == old.content
    changes = AuditEvent.objects.filter(action="worksheet.entry_corrected")
    assert changes.count() == 3
    for previous, saved in ((one, two), (two, three), (three, four)):
        event = changes.get(object_id=str(saved["id"]))
        assert event.before == {k: v for k, v in previous.items() if k != "recorded_at"}
        assert event.after == {k: v for k, v in saved.items() if k != "recorded_at"}
    assert event.before["record_sha256"] == OTHER and "record_sha256" not in event.after


def test_legacy_forms_duplicate_fields_and_explicit_retention(client, integrated):
    sheet = start(integrated)
    client.force_login(sheet.created_by)
    url_new = url("entry", sheet)
    posted = {"expected_revision": 1, "number": 1, "note": "Synthetic", **CITED}
    for key in COPY:
        assert client.post(url_new, posted | {key: ["", COPY[key]]}).status_code == 422
    assert client.post(url_new, posted).status_code == 302
    row = sheet.entries.get()
    path = url("correct", sheet, row)
    old = {
        "expected_revision": 2,
        "number": 1,
        "note": "Changed",
        "correction_reason": "Clarify the note",
    }
    bad = client.post(path, old | {"record_revision": "D"})
    assert bad.status_code == 422 and "retain_copy" in bad.context["form"].errors
    for name, value in COPY.items():
        assert bad.context["form"][name].value() == value
    assert client.post(path, old).status_code == 302
    second = sheet.entries.latest("pk")
    assert {key: getattr(second, key) for key in COPY} == COPY
    path = url("correct", sheet, second)
    changed = old | {"expected_revision": 3, "record_revision": "D", "correction_reason": "New ID"}
    for value in (["on", ""], "unknown"):
        assert client.post(path, changed | {"retain_copy": value}).status_code == 422
    assert client.post(path, changed | {"retain_copy": "on"}).status_code == 302
    result = client.get(url("detail", sheet)).content.decode()
    assert DIGEST in result and TEXT not in result and str(escape(TEXT)) in result
    assert "Synthetic  format" in result
    assert sheet.entries.latest("pk").record_revision == "D"


def test_linked_notation_and_checksum_in_print_and_exact_history_only(released):
    linked = start(released, sample=released["test"].sample)
    add(linked, 1, **CITED)
    linked.refresh_from_db()
    reviewed = sign(sign(linked, "submit"), "review", released["people"]["reviewer"])
    add(start(released), 1, **ARCHIVE, record_sha256=OTHER)
    _, _, files = unpack(export(released))
    package = json.loads(files["record.json"])
    [entry] = section(package, "worksheet_entries")["records"]
    assert {key: entry["fields"][key] for key in CITED} == CITED
    [saved] = section(package, "worksheets")["records"]
    assert saved["fields"]["submission"] == reviewed.submission
    assert OTHER.encode() not in files["record.json"]
    assert all(check["outcome"] == "intact" for check in package["checks"])
    text = subprocess.run(
        ["pdftotext", "-raw", "-", "-"], input=files["record.pdf"], capture_output=True, check=True
    ).stdout.decode()
    compact = "".join(text.split())
    assert DIGEST in compact and OTHER not in compact
    assert "".join(TEXT.split()) in compact


def test_existing_citation_is_unchanged_and_reviewable_after_upgrade(integrated):
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    from core.audit import record_event, snapshot
    from worksheets import services

    sheet = start(integrated)
    executor = MigrationExecutor(connection)
    leaves = executor.loader.graph.leaf_nodes()
    try:
        previous = executor.migrate([("worksheets", "0005_reading_origin")])
        old = previous.apps.get_model("worksheets", "Entry")
        assert not COPY.keys() & {field.name for field in old._meta.fields}
        with transaction.atomic():
            original = old.objects.create(
                worksheet_id=sheet.pk,
                worksheet_revision=2,
                number=1,
                note="Previous reference",
                recorded_by_id=sheet.created_by_id,
                **STRUCTURE,
            )
            sheet.revision += 1
            sheet.save(update_fields=["revision"])
            fields = snapshot(original)
            content = {
                key: v
                for key, v in fields.items()
                if key not in {"plan_reference", "planned_date", "archive_record_id"}
            }
            record_event(
                actor=sheet.created_by,
                obj=original,
                action="worksheet.entry_recorded",
                after=content,
                reason="Previous revision",
            )
        # Use the real signing service and the precise pre-upgrade record projection.
        from unittest.mock import patch

        previous_submission = {
            "entries": [
                {**content, "id": original.pk, "recorded_at": original.recorded_at.isoformat()}
            ],
            "checklist": None,
            "sample": "",
        }
        with patch.object(services, "_content", return_value=previous_submission):
            submitted = sign(sheet, "submit")
        before = signatures(sheet).values().get()
    finally:
        MigrationExecutor(connection).migrate(leaves)

    upgraded = Entry.objects.get(pk=original.pk)
    assert all(getattr(upgraded, key) == "" for key in COPY)
    assert services._content(submitted) == previous_submission
    reviewed = sign(submitted, "review", integrated["people"]["reviewer"])
    assert reviewed.submission == previous_submission
    assert signatures(sheet).filter(pk=before["id"]).values().get() == before
    assert AuditEvent.objects.get(action="worksheet.entry_recorded").after == content
