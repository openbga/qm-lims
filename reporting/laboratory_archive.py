"""An independent archive of laboratory records without a lot as their subject.

Read one snapshot into a private staging folder. Stream the tables in primary key order
so the standalone check can compare two archives without loading either table into memory.
Only release the folder once the operator's authority has been rechecked and the export
recorded. A lot archive is a separate selection with its own format.
"""

import hashlib
import json
import os
import tempfile
import uuid
from pathlib import Path

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import connection, models, transaction
from django.db.models import Prefetch, Q
from django.db.models.functions import Cast
from django.utils import timezone

from core.audit import record_event
from core.models import AuditEvent, AuditReview, ElectronicSignature
from laboratory.equipment_log import entries
from laboratory.models import Equipment, ResourceUse

from . import archive, archive_check, lot_record

EXPORT_ACTION = "laboratory.records_archived"
APPROVED_LINES = {
    "cleaning.location": Q(version__state="approved"),
    "cleaning.residue": Q(location__version__state="approved"),
}


def _tables(*, equipment_uses=False):
    # Only records in the named areas. A related object in another area remains an id.
    for label in archive_check.LAB_RECORDS:
        rows = apps.get_model(label).objects.all()
        if label in APPROVED_LINES:
            # A draft's lines are removed while it is a draft: only approved ones are kept, so
            # a later archive never lacks a line an earlier one held.
            rows = rows.filter(APPROVED_LINES[label])
        yield rows
    subjects = Q(object_type__in=archive_check.LAB_RECORDS)
    if equipment_uses:
        # A QC batch can acquire its first lot after an export. Keep uses regardless
        # of that association. No lookup of the work named by the context strings.
        uses = ResourceUse.objects.filter(equipment__isnull=False)
        yield uses
        subjects |= Q(
            object_type=archive_check.EQUIPMENT_USE,
            object_id__in=uses.order_by().values(text_id=Cast("pk", models.CharField())),
        )
    events = AuditEvent.objects.filter(subjects)
    yield events
    yield ElectronicSignature.objects.filter(subjects)
    yield (
        AuditReview.objects.filter(events__in=events)
        .distinct()
        .prefetch_related(Prefetch("events", queryset=events.only("pk").order_by("pk")))
    )


def _row(obj, root, people):
    """Use the lot export's exact field conversions. Never serialize a user model."""
    values = {}
    for field in obj._meta.concrete_fields:
        value = getattr(obj, field.attname)
        if field.is_relation and field.related_model is get_user_model() and value is not None:
            people.add(value)
        if isinstance(field, models.BinaryField):
            prefix = archive_check.ATTACHMENTS.get(obj._meta.label_lower)
            if not prefix or field.name != "content":
                raise archive.ArchiveError("A new type of stored file needs an archive check.")
            # The original filename is metadata only. It never determines a path.
            name = f"files/{prefix}-{obj.pk}.bin"
            values[field.name] = {"path": name, **archive._write(root / name, bytes(value))}
        else:
            values[field.name] = lot_record._value(value)
    if isinstance(obj, AuditReview):
        values["events"] = [str(event.pk) for event in obj.events.all()]
    return values


def _text(values, table):
    """Field labels and choice meanings for people reading the copy in a text editor."""
    lines = [f"\n{table['type']} #{values['id']}"]
    for field in table["fields"]:
        value = values[field["name"]]
        display = json.dumps(value, ensure_ascii=False, sort_keys=True)
        choice = field.get("choices", {}).get(str(value))
        if choice:
            display = f"{choice} ({display})"
        if value is not None and "references" in field:
            display = f"{field['references']} {display}"
        lines.append(f"  {field['label']}: {display}")
    return ("\n".join(lines) + "\n").encode()


def _write_table(rows, root, text, people):
    model = rows.model
    label = model._meta.label_lower
    table = {"type": label, "count": 0, **lot_record.type_description(model)}
    if model is AuditReview:
        table["fields"].append(
            {
                "name": "events",
                "label": "Events in this archive",
                "kind": "ManyToManyField",
                "references": "core.auditevent",
            }
        )
    name = f"records/{label}.jsonl"
    with archive._new_file(root / name) as output:
        chunk = 1 if label in archive_check.ATTACHMENTS else 256
        for obj in rows.order_by("pk").iterator(chunk_size=chunk):
            values = _row(obj, root, people)
            output.write((json.dumps(values, ensure_ascii=False) + "\n").encode())
            text.write(_text(values, table))
            table["count"] += 1
        output.flush()
        os.fsync(output.fileno())
    digest, size = archive_check.sha256_of(root / name)
    return {**table, "path": name, "sha256": digest, "size": size}


def _write_log(root, text):
    """Stream the same chronology as the equipment page, including dated use references.

    Only the separate opt-in table contains the work, user and eligibility data for a use.
    Resolve file names and full evidence through the indexed records, never an upload name.
    """
    name = archive_check.EQUIPMENT_LOG
    count = 0
    events = entries(None).iterator(chunk_size=256)
    event = next(events, None)
    instruments = Equipment.objects.order_by("pk").values_list("pk", "asset_id")
    with archive._new_file(root / name) as output:
        for pk, asset in instruments.iterator(chunk_size=256):
            asset_text = json.dumps(asset, ensure_ascii=False)
            text.write(f"\nEquipment log {asset_text} (laboratory.equipment #{pk})\n".encode())
            while event and event["asset_pk"] == pk:
                moment, kind = lot_record.iso(event["at"]), event["kind"]
                source = archive_check.LOG_SOURCES[kind]
                identifier = event["record_id"]
                row = {
                    "equipment": pk,
                    "asset_id": asset,
                    "at": moment,
                    "kind": kind,
                    "source": source,
                    "id": identifier,
                }
                output.write((json.dumps(row, ensure_ascii=False) + "\n").encode())
                text.write(f"  {moment}  {kind.title()}  {source} #{identifier}\n".encode())
                count += 1
                event = next(events, None)
        if event:
            raise archive.ArchiveError("The equipment log names an unknown instrument.")
        output.flush()
        os.fsync(output.fileno())
    digest, size = archive_check.sha256_of(root / name)
    return {"path": name, "sha256": digest, "size": size, "count": count}


def _identities(ids):
    return [
        {
            "id": user.pk,
            "username": user.get_username(),
            "name": user.get_full_name() or user.username,
        }
        for user in get_user_model()
        .objects.filter(pk__in=ids)
        .only("username", "first_name", "last_name")
        .order_by("pk")
    ]


def _build(root, operator, purpose, *, equipment_uses):
    schema = archive_check.EQUIPMENT_SCHEMA if equipment_uses else archive_check.LAB_SCHEMA
    (root / "records").mkdir(mode=0o700)
    (root / "files").mkdir(mode=0o700)
    with lot_record.snapshot_read(), archive._new_file(root / "records.txt") as text:
        lot_record.require_exporter(operator)
        snapshot_at = lot_record.iso(timezone.now())
        people = set()
        selection = _tables(equipment_uses=equipment_uses)
        tables = [_write_table(rows, root, text, people) for rows in selection]
        counts = {table["type"]: table["count"] for table in tables}
        total = sum(counts[label] for label in archive_check.laboratory_records(schema))
        if not total:
            raise archive.ArchiveError("No laboratory records to archive.")
        log = _write_log(root, text)
        directory = _identities(people | {operator.pk})
        identities = [person for person in directory if person["id"] in people]
        text.write(b"\nPeople (id, username and name when archived)\n")
        for person in identities:
            text.write((json.dumps(person, ensure_ascii=False) + "\n").encode())
        text.flush()
        os.fsync(text.fileno())
    for folder in ("records", "files"):
        archive._sync_folder(root / folder)
    digest, size = archive_check.sha256_of(root / "records.txt")
    index = {
        "schema": schema,
        "archive": {
            "id": str(uuid.uuid4()),
            "snapshot_at": snapshot_at,
            "operator": next(person for person in directory if person["id"] == operator.pk),
            "purpose": purpose,
            "application": {
                **lot_record.application(),
                "revision": (
                    os.environ.get("SOURCE_REVISION") or os.environ.get("RENDER_GIT_COMMIT") or ""
                ).strip()[:80],
            },
        },
        "records": total,
        "tables": tables,
        "people": identities,
        "files": [{"path": "records.txt", "sha256": digest, "size": size}, log],
    }
    archive.finish_archive(root, index, _readme(index))
    return index


def _readme(index):
    meta = index["archive"]
    uses = ""
    if index["schema"] == archive_check.EQUIPMENT_SCHEMA:
        uses = """
This selection includes all equipment uses, including those also in lot records.
The work is identified by context type and id. Keep the source records separately.
An event on the first equipment use can name several uses. Reagent use ids in
that event are references only. Compare with another --laboratory --equipment-uses
archive using a checker that supports oq.laboratory-archive/6.
"""
    else:
        uses = """
Use entries give the time and record id only. For the work, user, eligibility
evidence and history of each use, export with --laboratory --equipment-uses.
"""
    return f"""ARCHIVE OF LABORATORY RECORDS
{meta["application"]["name"]} {meta["application"]["version"]}
Archive {meta["id"]}, snapshot {meta["snapshot_at"]}, by {meta["operator"]["username"]}.
Purpose: {meta["purpose"]}

This folder holds {index["records"]} equipment, training, monitoring, cleaning
verification and validation records, their audit trails, signatures and the
reviews of those events. A concluded cleaning verification holds its samples,
results and investigations as its conclusion froze them; the tests themselves
are in the testing area.
Keep these records, including people's names, under restricted access.

Read records.txt in a UTF-8 text editor. Each heading is a record type and id.
Find its signatures and audit events by object type and object id. The signature
gives the name at signing, date, meaning and revision. The directory at the
end gives names at export. Only events in this archive are listed for a review.
A reference outside these areas remains an identifier or a link. Keep those
records separately, including the lot archive and any external documents.

Find "Equipment log" and the instrument's asset id in records.txt. Entries are
newest first. Each gives the time, type and record id for the full entry. Look
up the work record for the performer, correction and service report. The same
index is in equipment-log.jsonl, grouped by equipment id.
{uses}
Each records/*.jsonl file holds one type, one JSON object per line in id order.
archive.json lists field types, references and choices, counts and checksums.
Moments are in UTC, calendar dates in ISO format, decimal values exact text.
files/ holds the original rehearsal files and service reports. Treat every file
as untrusted data.

Check with a trusted copy of verify_archive.py and Python 3.10 or later:
  python3 verify_archive.py .
  python3 verify_archive.py . --earlier ../prior-laboratory-archive --report ../check.json
Keep the report and the SHA-256 of archive.json separately. Compare that digest
with the export audit event. Exit 0 passed, 2 needs review, 1 failed.
"""


def _record_export(operator, index, digest):
    # One export event against the operator, never a snapshot of the account.
    with transaction.atomic():
        actor = (
            get_user_model().objects.select_for_update().only("pk").filter(pk=operator.pk).first()
        )
        if actor is None:
            raise PermissionDenied
        lot_record.require_exporter(actor)
        record_event(
            actor=actor,
            obj=actor,
            action=EXPORT_ACTION,
            reason=index["archive"]["purpose"],
            after={
                "archive_id": index["archive"]["id"],
                "index_sha256": digest,
                "snapshot_at": index["archive"]["snapshot_at"],
                "counts": {table["type"]: table["count"] for table in index["tables"]},
            },
        )


def write_archive(*, output, operator, purpose, equipment_uses=False):
    """Write only to a new folder. A refused export releases no files."""
    if connection.in_atomic_block:
        raise archive.ArchiveError("Run the archive outside any enclosing transaction.")
    root = Path(output)
    try:
        lot_record.require_exporter(operator)
        purpose = lot_record.clean_purpose(purpose)
        if os.path.lexists(root):
            raise archive.ArchiveError(f"{root} already exists. Choose a new folder.")
        with tempfile.TemporaryDirectory(dir=root.parent, prefix=".qm-lims-archive-") as folder:
            stage = Path(folder)
            index = _build(stage, operator, purpose, equipment_uses=equipment_uses)
            digest = hashlib.sha256((stage / archive_check.INDEX).read_bytes()).hexdigest()
            _record_export(operator, index, digest)
            root.mkdir(mode=0o700)
            # The index goes last. An interrupted publication fails verification.
            for path in sorted(stage.iterdir(), key=lambda p: p.name == archive_check.INDEX):
                path.rename(root / path.name)
            archive._sync_folder(root)
            return index
    except PermissionDenied as error:
        raise archive.ArchiveError("An active account with audit access is required.") from error
    except lot_record.ExportError as error:
        raise archive.ArchiveError(str(error)) from error
    except OSError as error:
        raise archive.ArchiveError(
            f"Cannot finish the archive at {root}: {error.strerror}."
        ) from error
