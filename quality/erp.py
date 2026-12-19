"""Single-lot file exchange. The outside system never chooses a user or makes a QC decision."""

import hashlib
import json
import os
import re
import stat
import tempfile
from datetime import date
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.utils import timezone

from catalog.forms import reason_field
from catalog.models import Material
from core.audit import record_event, snapshot
from core.models import AuditEvent, ElectronicSignature, RuleSet
from core.services import applies_at, require_role
from reporting import evidence
from stability.gates import lot_blockers
from suppliers.models import Supplier

from . import rejection, services
from .forms import PLAIN_NUMBER, LotForm
from .models import Lot, LotState, ReceiptSource

INPUT = "oq.erp-lot/1"
OUTPUT = "oq.erp-decision/1"
MAX_BYTES = 64 * 1024
IMPORT_LOCK = 681_320
IMPORTED = "erp.lot_imported"
PREPARED = "erp.decision_prepared"
HEADER_FIELDS = {
    "schema",
    "origin",
    "source_revision",
    "lot_number",
    "material_code",
    "rule_code",
    "rule_version",
}
ORIGIN_FIELDS = {"system", "kind", "document", "line"}
SOURCES = {"goods_receipt": ReceiptSource.SUPPLIER, "production_order": ReceiptSource.ON_SITE}


def operator_of(username, role):
    """As for archiving, the trusted command operator names their own active account."""
    actor = get_user_model().objects.filter(username=username).first()
    if actor is None:
        raise ValidationError("Name the active staff account running this command.")
    require_role(actor, role)
    return actor


def _lock_actor(actor, role):
    actor = get_user_model().objects.select_for_update(no_key=True).filter(pk=actor.pk).first()
    if actor is None:
        raise PermissionDenied("Active account required.")
    require_role(actor, role)
    return actor


def read_file(path):
    """Read a bounded regular file once, without following a link or waiting for a pipe."""
    if not stat.S_ISREG(Path(path).lstat().st_mode):
        raise ValidationError("The input must be a regular file, not a link or device.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValidationError("The input must be a regular file.")
        return stream.read(MAX_BYTES + 1)


def _unique_keys(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValidationError("A field occurs more than once in the document.")
    return values


def _text(value):
    return isinstance(value, str) and value == value.strip() and value.isprintable()


def _positive_integer(value):
    return type(value) is int and 1 <= value <= 2_147_483_647


def _check_identifiers(data):
    origin = data["origin"]
    if (
        not isinstance(origin, dict)
        or set(origin) != ORIGIN_FIELDS
        or not all(_text(v) and 0 < len(v) <= 120 for v in origin.values())
        or origin["kind"] not in SOURCES
    ):
        raise ValidationError("State the source system, document kind, number and line.")
    if not all(
        _text(data[key]) and 0 < len(data[key]) <= 120
        for key in ("source_revision", "lot_number", "material_code", "rule_code")
    ) or not _positive_integer(data["rule_version"]):
        raise ValidationError("State the source revision, lot, material and exact rule version.")


def _parse(content):
    if not isinstance(content, bytes) or len(content) > MAX_BYTES:
        raise ValidationError("Supply a UTF-8 JSON document of at most 64 KiB.")
    try:
        data = json.loads(content.decode("utf-8"), object_pairs_hook=_unique_keys)
    except (ValueError, RecursionError) as exc:
        raise ValidationError("Supply one valid UTF-8 JSON document.") from exc
    if (
        not isinstance(data, dict)
        or set(data) != HEADER_FIELDS | {"receipt"}
        or data["schema"] != INPUT
    ):
        raise ValidationError(f"Expected exactly the fields of {INPUT}.")
    _check_identifiers(data)
    origin, receipt = data["origin"], data["receipt"]
    if not isinstance(receipt, dict) or set(receipt) != set(services.RECEIPT_FIELDS):
        raise ValidationError("Supply all the receipt fields, and only those fields.")
    if not _positive_integer(receipt["containers"]) or not all(
        _text(v) for key, v in receipt.items() if key not in {"supplier", "containers"}
    ):
        raise ValidationError("Use a whole container count and plain text for receipt details.")
    if receipt["source"] != SOURCES[origin["kind"]]:
        raise ValidationError("The receipt source does not match the kind of document.")
    supplier = receipt["supplier"]
    if receipt["source"] == ReceiptSource.SUPPLIER:
        if not _text(supplier) or not supplier:
            raise ValidationError("Supply the registered supplier code.")
    elif supplier is not None:
        raise ValidationError("A production order cannot name a supplier.")
    if not PLAIN_NUMBER.fullmatch(receipt["quantity"]):
        raise ValidationError("The quantity must be a plain decimal string.")
    try:
        received = date.fromisoformat(receipt["received_on"])
    except ValueError as exc:
        raise ValidationError("Use YYYY-MM-DD for the date received.") from exc
    if received.isoformat() != receipt["received_on"]:
        raise ValidationError("Use YYYY-MM-DD for the date received.")
    return data


def _check_origin(origin, digest):
    # There is no existing lot to lock on first receipt. Serialise just this document line,
    # even for different operators, proposed lot numbers, rule sets or source revisions.
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(%s, hashtext(%s))",
            [IMPORT_LOCK, json.dumps(origin, sort_keys=True)],
        )
    existing = AuditEvent.objects.filter(
        action=IMPORTED, object_type=Lot._meta.label_lower, after__origin=origin
    ).first()
    if existing:
        if existing.after.get("sha256") == digest:
            raise ValidationError("This document line has already been imported.")
        raise ValidationError("This document line conflicts with a previous import. Check the lot.")


def _lot_form(data, reason):
    material = Material.objects.filter(code=data["material_code"]).first()
    if material is None:
        raise ValidationError("Unknown material code. Use a registered material.")
    # The sampling form matches the material as received to the name or code.
    if not _text(material.name):
        raise ValidationError("The material name cannot be recorded exactly on the receipt.")
    if (
        Material.objects.filter(Q(name__iexact=material.name) | Q(code__iexact=material.name))
        .exclude(pk=material.pk)
        .exists()
    ):
        raise ValidationError("The material name would identify more than one material.")
    rules = (
        RuleSet.objects.select_for_update()
        .filter(code=data["rule_code"], version=data["rule_version"])
        .first()
    )
    if (
        rules is None
        or RuleSet.objects.filter(applies_at(timezone.now()), code=rules.code)
        .exclude(pk=rules.pk)
        .exists()
    ):
        raise ValidationError("The rule version is unknown or not uniquely in force.")
    receipt = data["receipt"]
    supplier = None
    if receipt["supplier"] is not None:
        supplier = Supplier.objects.filter(code=receipt["supplier"]).first()
        if supplier is None:
            raise ValidationError("Unknown supplier code. Use a registered supplier.")
    form = LotForm(
        {
            **receipt,
            "supplier": supplier.pk if supplier else None,
            "number": data["lot_number"],
            "material": material.name,
            "rules": rules.pk,
            "reason": reason,
        }
    )
    if not form.is_valid():
        raise ValidationError(
            [f"{key}: {error}" for key, errors in form.errors.items() for error in errors]
        )
    return form


@transaction.atomic
def import_lot(*, actor, content, reason):
    """Record one new lot and its source marker in the same transaction as the receipt."""
    actor = _lock_actor(actor, "analyst")
    data = _parse(content)
    digest = hashlib.sha256(content).hexdigest()
    _check_origin(data["origin"], digest)
    form = _lot_form(data, reason)
    values = form.cleaned_data
    try:
        lot = services.receive_lot(
            actor=actor,
            number=values["number"],
            material=values["material"],
            rules=values["rules"],
            reason=values["reason"],
            receipt=form.receipt_values(),
        )
    except IntegrityError as exc:
        # A concurrent receipt through the staff page can win the unique lot number.
        if Lot.objects.filter(number=values["number"]).exists():
            raise ValidationError("This lot number already exists.") from exc
        raise
    record_event(
        actor=actor,
        action=IMPORTED,
        obj=lot,
        reason=values["reason"],
        after={
            **{key: data[key] for key in HEADER_FIELDS},
            "receipt_id": services.current_receipt(lot).pk,
            "sha256": digest,
            "size": len(content),
        },
    )
    return lot


def _decision_signature(lot):
    expected = {LotState.RELEASED: "approved", LotState.REJECTED: "rejected"}.get(lot.state)
    if not expected:
        raise ValidationError("Only a signed QC release or rejection can be exported.")
    try:
        signature = ElectronicSignature.objects.select_related("audit_event").get(
            object_type=lot._meta.label_lower,
            object_id=str(lot.pk),
            meaning__in=["approved", "rejected", "cancelled"],
        )
    except (ElectronicSignature.DoesNotExist, ElectronicSignature.MultipleObjectsReturned) as exc:
        raise ValidationError("The lot must have exactly one signed decision.") from exc
    event = signature.audit_event
    current = snapshot(lot)
    # Decisions signed before 0018 have no client field. Accept their exact original
    # shape only for an unlinked lot. The stored content, hash and audit stay intact.
    if (
        lot.client_id is None
        and isinstance(signature.content, dict)
        and "client" not in signature.content
    ):
        current.pop("client")
    if (
        signature.meaning != expected
        or signature.revision != lot.revision
        or signature.content != current
        or signature.content_hash != evidence.canonical_hash(signature.content)
        or event.object_type != signature.object_type
        or event.object_id != signature.object_id
        or event.actor_id != signature.signer_id
        or event.action != f"signed.{expected}"
        or event.after != signature.content
        or not isinstance(event.before, dict)
        or event.before.get("state") != LotState.QUARANTINE
        or event.before.get("revision") != lot.revision - 1
        or not event.reason.strip()
        or signature.signer_id in services.disposition_authors(lot)
    ):
        raise ValidationError("The signature and audit do not verify this lot's decision.")
    return signature


def _import_record(lot, receipt):
    """The original document line, never inferred from an editable delivery reference."""
    try:
        event = AuditEvent.objects.get(
            action=IMPORTED, object_type=lot._meta.label_lower, object_id=str(lot.pk)
        )
    except AuditEvent.DoesNotExist:
        return None
    except AuditEvent.MultipleObjectsReturned as exc:
        raise ValidationError("This lot has more than one import record.") from exc
    source = event.after
    if not isinstance(source, dict) or not HEADER_FIELDS.issubset(source):
        raise ValidationError("The import record is incomplete.")
    _check_identifiers(source)
    original = lot.receipts.filter(corrects__isnull=True).first()
    if (
        source["schema"] != INPUT
        or source["lot_number"] != lot.number
        or source["rule_code"] != lot.rules.code
        or not Material.objects.filter(code=source["material_code"], name=lot.material).exists()
        or event.actor_id != lot.created_by_id
        or not _text(source.get("sha256"))
        or not re.fullmatch("[a-f0-9]{64}", source["sha256"])
        or original is None
        or type(source.get("receipt_id")) is not int
        or original.pk != source["receipt_id"]
        or original.recorded_by_id != event.actor_id
        or original.source != SOURCES[source["origin"]["kind"]]
        or receipt.source != original.source
        or receipt.supplier_id != original.supplier_id
    ):
        raise ValidationError("The source record does not match this receipt.")
    return {
        key: source[key]
        for key in ("origin", "source_revision", "material_code", "receipt_id", "sha256")
    }


def _decision(lot):
    signature = _decision_signature(lot)
    receipt = services.current_receipt(lot)
    if receipt is None:
        raise ValidationError("The lot needs an identifiable receipt.")
    source = _import_record(lot, receipt)
    stored = lot.disposition_evidence
    if lot.state == LotState.RELEASED:
        # The development-only manual path has no signed requirement assignment. The same
        # evidence checks as reporting also cover holds, dates and the end of the lot's use.
        assignment = evidence.frozen_assignment_payload(lot)
        if not assignment or assignment.get("lot") != {"id": lot.pk, "number": lot.number}:
            raise ValidationError("The signed release needs its verified requirement assignment.")
        if source and (assignment.get("material") or {}).get("code") != source["material_code"]:
            raise ValidationError("The release and the import identify different materials.")
        if lot_blockers(lot) or evidence.release_blockers(evidence.collect_release_evidence(lot)):
            raise ValidationError(
                "The release is held, its dates prevent use or its evidence is incomplete. "
                "Check the lot."
            )
    elif (
        not isinstance(stored, dict)
        or stored.get("schema") != rejection.REJECTION_SCHEMA
        or stored.get("decision") != LotState.REJECTED
        or stored.get("grounds") not in rejection.RejectionGrounds.values
        or stored.get("receipt") != {"id": receipt.pk, **services.receipt_content(receipt)}
    ):
        raise ValidationError("The signed rejection does not match the lot and receipt.")
    elif source and (requirements := stored.get("requirements")):
        # A rejection at receipt may legitimately precede assignment. If the signature
        # names an assignment, its material must still agree with the imported line.
        if not lot.qc_assignments.filter(
            pk=requirements["assignment"],
            payload_hash=requirements["hash"],
            status=requirements["status"],
            material__code=source["material_code"],
        ).exists():
            raise ValidationError("The rejection and the import identify different materials.")
    return {
        "schema": OUTPUT,
        "lot_number": lot.number,
        "lot_id": lot.pk,
        "lot_revision": lot.revision,
        "material": lot.material,
        "rule_code": lot.rules.code,
        "rule_version": lot.rules.version,
        "receipt_id": receipt.pk,
        "shipment_ref": receipt.shipment_ref,
        "import": source,
        "decision": lot.state,
        "signature": {
            "id": signature.pk,
            "signer_id": signature.signer_id,
            "signed_at": signature.signed_at.isoformat(),
            "meaning": signature.meaning,
            "content_hash": signature.content_hash,
            "audit_event": str(signature.audit_event_id),
        },
    }


def export_decision(*, actor, number, reason, output):
    """Prepare and audit one decision, then publish the complete file without overwriting.

    The database and filesystem do not commit together. The audit records preparation, never
    a claim that another system received the bytes. A failed publication is safe to retry.
    """
    require_role(actor, "quality")
    reason = reason_field("Reason").clean(reason)
    destination = Path(output)
    if os.path.lexists(destination):
        raise ValidationError("Choose a new file. Existing files are never replaced.")
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".erp-", mode="wb") as tmp:
        with transaction.atomic(durable=True):
            actor = _lock_actor(actor, "quality")
            try:
                lot = Lot.objects.select_for_update().get(number=number)
            except Lot.DoesNotExist as exc:
                raise ValidationError("No lot has that number.") from exc
            document = _decision(lot)
            content = (json.dumps(document, indent=2, sort_keys=True) + "\n").encode()
            digest = hashlib.sha256(content).hexdigest()
            tmp.write(content)
            tmp.flush()
            os.fsync(tmp.fileno())
            record_event(
                actor=actor,
                action=PREPARED,
                obj=lot,
                reason=reason,
                after={
                    "schema": OUTPUT,
                    "decision": lot.state,
                    "lot_revision": lot.revision,
                    "signature": document["signature"]["id"],
                    "sha256": digest,
                    "size": len(content),
                },
            )
        # A concurrent writer, including a symlink, cannot be replaced between check and publish.
        os.link(tmp.name, destination)
    return digest
