"""Check a lot or laboratory archive without OpenBGA QM LIMS.

A lot archive (written by ``manage.py archive_records``) is a folder holding one record package
per lot (``lots/*.zip``, each the lot's printed copy, electronic copy and stored files with
their own SHA256SUMS), an index (``archive.json``), a ``SHA256SUMS`` list of every other file
and a copy of this file as ``verify_archive.py``. The check reads only the folder: it needs no
database, no application and no network, so it can be run throughout the retention period and
after the system is retired.

A laboratory archive (written with ``--laboratory``) contains a readable text copy,
a JSON Lines table per record type, instrument logs, original service reports and
rehearsal files, and the same outer checks.
With ``--equipment-uses`` it includes a further table of equipment uses. Compare the
same selections only. Tables are read one at a time, in record id order.

    python3 verify_archive.py ARCHIVE [--earlier EARLIER_ARCHIVE] [--report REPORT.json]

It checks that the archive is complete (every package the index lists, nothing more, and as
many packages as lots were selected), that every file matches its SHA-256, that every package
opens with intact members, that each electronic copy reads as the record it claims to be and
each PDF has the structure a reader needs, and that the evidence was intact when it was
archived. With ``--earlier``, it also checks that everything an earlier archive held is still
in this one unchanged: every lot, record, signature, audit event and file, as after an upgrade.

This file uses only the Python standard library and runs on Python 3.10 or later. Its exit
status is 0 when every check passes, 2 when nothing failed but some findings need a person's
review (values that changed since the earlier archive, evidence that already differed when it
was archived), and 1 when a check failed.
"""

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import uuid
import zipfile
from datetime import datetime, timezone

INDEX = "archive.json"
SUMS = "SHA256SUMS"
INDEX_SCHEMA = "oq.record-archive/1"
LEGACY_LAB = "oq.laboratory-archive/1"
LEGACY_EQUIPMENT = "oq.laboratory-archive/2"
LOG_LAB = "oq.laboratory-archive/3"
LOG_EQUIPMENT = "oq.laboratory-archive/4"
# The current selections: /3 and /4 with the cleaning verification records.
LAB_SCHEMA = "oq.laboratory-archive/5"
EQUIPMENT_SCHEMA = "oq.laboratory-archive/6"
LAB_SCHEMAS = (
    LEGACY_LAB,
    LEGACY_EQUIPMENT,
    LOG_LAB,
    LOG_EQUIPMENT,
    LAB_SCHEMA,
    EQUIPMENT_SCHEMA,
)
# Each line is one selection in the order its schemas were introduced: a later archive of the
# same line upgrades an earlier one, never the other way round.
UPGRADES = ((LEGACY_LAB, LOG_LAB, LAB_SCHEMA), (LEGACY_EQUIPMENT, LOG_EQUIPMENT, EQUIPMENT_SCHEMA))
# Schemas with the compact equipment log.
WITH_LOG = (LOG_LAB, LOG_EQUIPMENT, LAB_SCHEMA, EQUIPMENT_SCHEMA)
EQUIPMENT_LOG = "equipment-log.jsonl"
EQUIPMENT_USE = "laboratory.resourceuse"
PLAN = "laboratory.instrumentcheckplan"
CHECK = "laboratory.instrumentcheck"
READING = "laboratory.checkreading"
WORK = "laboratory.equipmentwork"
SERVICE_REPORT = "laboratory.servicereport"
ATTACHMENTS = {"validation.rehearsalfile": "rehearsal", SERVICE_REPORT: "service-report"}
LOG_SOURCES = {
    "calibration": "laboratory.calibration",
    "check": CHECK,
    "maintenance": WORK,
    "repair": WORK,
    "service": "core.auditevent",
    "use": EQUIPMENT_USE,
}
# This explicit list is shared by the exporter and its standalone check. Account and
# credential models are never export tables. Other areas remain external references.
LEGACY_RECORDS = (
    "laboratory.equipment",
    "laboratory.deviceconnection",
    "laboratory.calibration",
    "laboratory.trainingrecord",
    "laboratory.qualification",
    "monitoring.point",
    "monitoring.limits",
    "monitoring.limitline",
    "monitoring.sample",
    "monitoring.reading",
    "monitoring.investigation",
    "monitoring.covered",
    "monitoring.coveredtrend",
    "monitoring.schedule",
    "monitoring.missed",
    "monitoring.route",
    "monitoring.stop",
    "monitoring.isolate",
    "monitoring.identification",
    "validation.useacceptance",
    "validation.rehearsal",
    "validation.rehearsalfile",
    "validation.periodicreview",
    "validation.reviewfinding",
    "validation.accessdecision",
)
LOG_RECORDS = LEGACY_RECORDS + (PLAN, CHECK, READING, SERVICE_REPORT, WORK)
CLEANING_RECORDS = (
    "cleaning.plan",
    "cleaning.version",
    "cleaning.location",
    "cleaning.residue",
    "cleaning.verification",
    "cleaning.sample",
)
LAB_RECORDS = LOG_RECORDS + CLEANING_RECORDS
LAB_HISTORY = ("core.auditevent", "core.electronicsignature", "core.auditreview")
LAB_TABLES = LAB_RECORDS + LAB_HISTORY
# These fields stay frozen even when a later approval supersedes a record.
# Compare them with their own signature, without comparing the later revision.
FROZEN_FIELDS = {
    "monitoring.limits": ("approved", ("content", "content_hash")),
    "monitoring.sample": ("reviewed", ("content", "content_hash")),
    "monitoring.investigation": ("concluded", ("content", "content_hash")),
    "cleaning.version": ("approved", ("content", "content_hash")),
    "cleaning.verification": ("concluded", ("content", "content_hash")),
    "validation.useacceptance": ("accepted", ("configuration", "configuration_hash")),
    "validation.rehearsal": ("accepted", ("evidence",)),
}
RECORD_SCHEMA = "oq.lot-record/1"
MANIFEST_SCHEMA = "oq.lot-record-manifest/1"
REPORT_FORMAT = "oq.archive-check/1"

PASSED, FAILED, REVIEW, NOT_CHECKED = "passed", "failed", "review", "not checked"
EXIT = {PASSED: 0, FAILED: 1, REVIEW: 2}
# The summary printed lists at most this many problems per check; the report keeps them all.
LISTED = 50
CHUNK = 1024 * 1024
SUM_LINE = re.compile(r"^([0-9a-f]{64})  (\S(?:.*\S)?)$")
STARTXREF = re.compile(rb"startxref\s+(\d{1,15})\s+%%EOF\s*$")
OBJECT = re.compile(rb"\d+\s+\d+\s+obj\b")
# Kinds of record whose content never changes once written: an earlier archive's copy must be
# found unchanged in a later one.
FIXED = {"signatures": "signature", "audit_trail": "audit event", "audit_reviews": "audit review"}


class Check:
    def __init__(self, name):
        self.name = name
        self.problems = []
        self.counted = 0
        self.status = None

    def problem(self, text):
        self.problems.append(text)

    def result(self, summary_ok, summary_failed=None, status=None):
        """The check's result: ``status`` when problems were found (failed by default)."""
        count = len(self.problems)
        if self.status == NOT_CHECKED:
            summary = summary_failed
        elif count:
            self.status = status or FAILED
            summary = summary_failed or f"{count} problem{'' if count == 1 else 's'}"
        else:
            self.status = PASSED
            summary = summary_ok
        return {
            "check": self.name,
            "status": self.status,
            "summary": summary,
            "problems": list(self.problems),
            "problem_count": count,
        }

    def skip(self, why):
        self.status = NOT_CHECKED
        return self.result(None, why)


def mapping(value):
    return value if isinstance(value, dict) else {}


def sequence(value):
    return value if isinstance(value, list) else []


def key(value):
    """A value as text that compares exactly (1, 1.0 and true differ), usable as a key."""
    return json.dumps(value, sort_keys=True)


def sha256_of(path):
    digest, size = hashlib.sha256(), 0
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def inside(name):
    """Whether a relative name stays inside the folder it is read from."""
    if not isinstance(name, str) or not name:
        return False
    if name.startswith(("/", "\\")) or "\\" in name or re.match(r"^[A-Za-z]:", name):
        return False
    return all(part not in ("", ".", "..") for part in name.split("/"))


def read_sums(text, where):
    """The entries of a SHA256SUMS text, and the lines that are not entries."""
    entries, bad = {}, []
    for number, line in enumerate(text.splitlines(), 1):
        match = SUM_LINE.match(line)
        if not match or not inside(match.group(2).lstrip("*")):
            bad.append(f"{where} line {number} is not '<sha256>  <relative path>'")
            continue
        name = match.group(2).lstrip("*")
        if name in entries:
            bad.append(f"{where} lists {name} twice")
        entries[name] = match.group(1)
    return entries, bad


def files_under(root):
    """The regular files under ``root`` as relative names, and the entries that are not regular
    files or folders (symbolic links, devices) or could not be read: an archive holds its own
    bytes, so those are findings."""
    found, odd = [], []

    def unreadable(error):
        odd.append(f"{error.filename}: {error.strerror}")

    for folder, folders, names in os.walk(root, onerror=unreadable):
        folders.sort()
        for name in sorted(folders + names):
            path = os.path.join(folder, name)
            relative = os.path.relpath(path, root).replace(os.sep, "/")
            mode = os.lstat(path).st_mode
            if stat.S_ISLNK(mode) or not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                odd.append(f"{relative} is not a regular file or folder (a link or a device)")
                if name in folders:
                    folders.remove(name)
            elif stat.S_ISREG(mode):
                found.append(relative)
    return sorted(found), odd


def pdf_problem(data):
    """What keeps a PDF reader from finding its contents, or None: a PDF header, an end-of-file
    marker and a cross-reference position that points at a cross-reference table or stream."""
    if not data.startswith(b"%PDF-"):
        return "does not start with a PDF header"
    match = STARTXREF.search(data[-2048:])
    if not match:
        return "has no cross-reference position and end-of-file marker at its end"
    position = int(match.group(1))
    if position >= len(data):
        return "names a cross-reference position beyond its end"
    target = data[position : position + 40]
    if not (target.startswith(b"xref") or OBJECT.match(target)):
        return "names a cross-reference position that holds no cross-reference"
    return None


def load_json(data, what, check):
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as error:
        check.problem(f"{what} is not readable JSON: {error}")
        return None


def is_document(name):
    """The members whose form is checked: the printed and electronic copies and the issued
    certificates with their data. Raw-data files are kept as uploaded and checked by hash only."""
    return name in ("manifest.json", "record.json", "record.pdf") or (
        name.startswith("files/certificates/") and name.endswith((".pdf", "-data.json"))
    )


# One package -------------------------------------------------------------------------------


def _member_sha256(archive, name):
    digest = hashlib.sha256()
    with archive.open(name) as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_package(archive, where, integrity):
    """The package's SHA256SUMS entries and its documents, or None when it cannot be checked
    further. Every member is hashed as it is read, in chunks."""
    broken = archive.testzip()
    if broken is not None:
        integrity.problem(f"{where}: member {broken} fails its CRC check")
        return None
    names = [i.filename for i in archive.infolist() if not i.is_dir()]
    if len(set(names)) != len(names):
        # Tools disagree on which of two members of one name they read: refuse both.
        integrity.problem(f"{where} holds two members of the same name")
        return None
    folders = {name.split("/", 1)[0] for name in names}
    if len(folders) != 1 or not all("/" in n and inside(n) for n in names):
        integrity.problem(f"{where} does not hold one folder of relative names")
        return None
    folder = folders.pop()
    members = {n[len(folder) + 1 :]: n for n in names}
    for required in (SUMS, "manifest.json", "record.json", "record.pdf"):
        if required not in members:
            integrity.problem(f"{where} has no {required}")
    if SUMS not in members:
        return None
    sums, bad = read_sums(archive.read(members[SUMS]).decode("utf-8", "replace"), where)
    for line in bad:
        integrity.problem(line)
    for name in sorted(set(members) - {SUMS} - set(sums)):
        integrity.problem(f"{where}: {name} is not in its SHA256SUMS")
    contents = {}
    for name, expected in sorted(sums.items()):
        if name not in members:
            integrity.problem(f"{where}: {name} is in its SHA256SUMS but missing")
            continue
        if _member_sha256(archive, members[name]) != expected:
            integrity.problem(f"{where}: {name} does not match its SHA-256")
        if is_document(name):
            contents[name] = archive.read(members[name])
    return sums, contents


def check_package(path, listed, checks):
    """Check one package against its own lists and the index entry ``listed``; return the
    electronic copy it holds, or None."""
    integrity, readable, evidence = checks["packages"], checks["readable"], checks["evidence"]
    where = listed.get("path")
    try:
        with zipfile.ZipFile(path) as archive:
            found = _read_package(archive, where, integrity)
    except Exception as error:  # an untrusted file: any failure to read it is a finding
        integrity.problem(f"{where} cannot be read: {error.__class__.__name__}: {error}")
        return None
    if found is None:
        return None
    sums, contents = found
    integrity.counted += 1

    record = None
    if "record.json" in contents:
        record = load_json(contents["record.json"], f"{where} record.json", readable)
    if "manifest.json" in contents:
        manifest = load_json(contents["manifest.json"], f"{where} manifest.json", readable)
        if manifest is not None and mapping(manifest).get("schema") != MANIFEST_SCHEMA:
            readable.problem(f"{where} manifest.json is not {MANIFEST_SCHEMA}")
        elif manifest is not None:
            stated = {
                key(mapping(e).get("path")): mapping(e).get("sha256")
                for e in sequence(manifest.get("files"))
            }
            if stated != {key(k): v for k, v in sums.items() if k != "manifest.json"}:
                integrity.problem(f"{where}: manifest.json and SHA256SUMS list different files")
    for name, data in sorted(contents.items()):
        if name.endswith(".pdf"):
            problem = pdf_problem(data)
            if problem:
                readable.problem(f"{where}: {name} {problem}")
            else:
                readable.counted += 1
        elif name.startswith("files/"):
            if load_json(data, f"{where} {name}", readable) is not None:
                readable.counted += 1
    if record is None:
        return None
    if not isinstance(record, dict) or record.get("schema") != RECORD_SCHEMA:
        readable.problem(f"{where} record.json is not {RECORD_SCHEMA}")
        return None
    readable.counted += 1
    export, lot = mapping(record.get("export")), mapping(listed.get("lot"))
    if key(export.get("id")) != key(listed.get("export_id")):
        integrity.problem(f"{where}: record.json is not the export the index names")
    exported = mapping(export.get("lot"))
    if key([exported.get("id"), exported.get("number")]) != key([lot.get("id"), lot.get("number")]):
        integrity.problem(f"{where}: record.json is the record of another lot")
    digest = hashlib.sha256(contents.get("record.json", b"")).hexdigest()
    if digest != listed.get("record_json_sha256"):
        integrity.problem(f"{where}: record.json does not match the SHA-256 in the index")
    for entry in sequence(record.get("files")):
        name = mapping(entry).get("path")
        if not isinstance(name, str) or sums.get(name) != mapping(entry).get("sha256"):
            integrity.problem(f"{where}: stored file {name} is missing or differs")
    for item in sequence(record.get("checks")):
        item = mapping(item)
        if item.get("outcome") != "intact":
            evidence.problem(
                f"lot {lot.get('number')}: {item.get('check')} of {item.get('record')} "
                "already differed in the system when it was archived"
            )
    evidence.counted += 1
    return record


# The archive -------------------------------------------------------------------------------


def laboratory_records(schema):
    """Each schema has an exact selection, independent of the tables the index claims."""
    if schema == LEGACY_LAB:
        return LEGACY_RECORDS
    if schema == LEGACY_EQUIPMENT:
        return LEGACY_RECORDS + (EQUIPMENT_USE,)
    if schema == LOG_LAB:
        return LOG_RECORDS
    if schema == LOG_EQUIPMENT:
        return LOG_RECORDS + (EQUIPMENT_USE,)
    if schema == LAB_SCHEMA:
        return LAB_RECORDS
    if schema == EQUIPMENT_SCHEMA:
        return LAB_RECORDS + (EQUIPMENT_USE,)
    raise ValueError("unknown laboratory archive schema")


def _read_index(root, index_check):
    index_path = os.path.join(root, INDEX)
    if not os.path.isdir(root):
        index_check.problem(f"{root} is not a folder")
        return None
    if os.path.islink(index_path) or not os.path.isfile(index_path):
        index_check.problem(
            f"{INDEX} is missing: the archive was not finished, or this is not an archive"
        )
        return None
    with open(index_path, "rb") as handle:
        index = load_json(handle.read(), INDEX, index_check)
    if index is None:
        return None
    if mapping(index).get("schema") in LAB_SCHEMAS:
        return index
    if not isinstance(index, dict) or index.get("schema") != INDEX_SCHEMA:
        index_check.problem(f"{INDEX} is not {INDEX_SCHEMA}")
        return None
    if not isinstance(index.get("packages"), list) or not all(
        isinstance(p, dict) for p in index["packages"]
    ):
        index_check.problem(f"{INDEX} lists no packages")
        return None
    return index


def _check_sums(root, index, sums_check):
    present, odd = files_under(root)
    present = set(present)
    for line in odd:
        sums_check.problem(line)
    sums_path = os.path.join(root, SUMS)
    if os.path.islink(sums_path) or not os.path.isfile(sums_path):
        sums_check.problem(f"{SUMS} is missing")
        return present
    with open(sums_path, encoding="utf-8", errors="replace") as handle:
        sums, bad = read_sums(handle.read(), SUMS)
    for line in bad:
        sums_check.problem(line)
    for name in sorted(set(present) - set(sums) - {SUMS}):
        sums_check.problem(f"{name} is in the folder but not in {SUMS}")
    for name, expected in sorted(sums.items()):
        path = os.path.join(root, *name.split("/"))
        if name not in present:
            sums_check.problem(f"{name} is in {SUMS} but missing")
        elif sha256_of(path)[0] != expected:
            sums_check.problem(f"{name} does not match its SHA-256")
        else:
            sums_check.counted += 1
    if INDEX in present and INDEX not in sums:
        sums_check.problem(f"{INDEX} is not in {SUMS}")
    for entry in sequence(mapping(index).get("files")):
        name = mapping(entry).get("path")
        if not inside(name) or sums.get(name) != mapping(entry).get("sha256"):
            sums_check.problem(f"{name} is in {INDEX} but missing or different")
    return present


def check_archive(root):
    """Check ``root``. Return (checks, index, records by lot or laboratory table paths)."""
    names = ("index", "checksums", "completeness", "packages", "readable", "evidence")
    checks = {name: Check(name) for name in names}
    complete = checks["completeness"]
    records = {}
    index = _read_index(root, checks["index"])
    results = [
        checks["index"].result(
            f"{INDEX} is an archive index ({mapping(index).get('schema')})",
            "the archive has no readable index",
        )
    ]
    if not os.path.isdir(root):
        results.append(checks["checksums"].skip("not checked: the archive is not a folder"))
        present = []
    else:
        present = _check_sums(root, index, checks["checksums"])
        results.append(
            checks["checksums"].result(
                f"{checks['checksums'].counted} files match {SUMS}; no file is missing or unlisted"
            )
        )
    if index is None:
        for name in names[2:]:
            results.append(checks[name].skip("not checked: the archive has no readable index"))
        return results, None, records

    if index["schema"] in LAB_SCHEMAS:
        lab_checks, paths = LaboratoryCheck(root, present, index["schema"]).results(index)
        return results + lab_checks, index, paths

    packages = index["packages"]
    expected = mapping(index.get("selection")).get("lots_selected")
    if not packages:
        complete.problem("the index lists no package")
    if key(expected) != key(len(packages)):
        complete.problem(f"the index lists {len(packages)} packages for {expected} lots selected")
    seen = set()
    for listed in packages:
        lot = mapping(listed.get("lot"))
        name, number = listed.get("path"), lot.get("number")
        try:
            if key(lot.get("id")) in seen:
                complete.problem(f"lot {number} is listed twice")
            seen.add(key(lot.get("id")))
            if not inside(name) or not name.startswith("lots/"):
                complete.problem(f"the package of lot {number} has no path under lots/")
                continue
            if name not in present:
                complete.problem(f"{name} (lot {number}) is missing")
                continue
            digest, size = sha256_of(os.path.join(root, *name.split("/")))
            if digest != listed.get("sha256") or size != listed.get("size"):
                complete.problem(f"{name} does not match the size and SHA-256 in the index")
                continue
            complete.counted += 1
            record = check_package(os.path.join(root, *name.split("/")), listed, checks)
            if record is not None:
                records[key(lot.get("id"))] = (listed, record)
        except Exception as error:  # a malformed index entry is a finding, not a crash
            complete.problem(f"the package of lot {number} cannot be checked: {error!r}")
    unread = len(packages) - len(records)
    if unread:
        for name in ("readable", "evidence"):
            checks[name].problem(
                f"{unread} of {len(packages)} packages could not be read (see completeness "
                "and packages)"
            )
    listed_paths = {p.get("path") for p in packages}
    for name in sorted(present):
        if name.startswith("lots/") and name not in listed_paths:
            complete.problem(f"{name} is in the folder but not in the index")
    evidence = checks["evidence"]
    damaged = [p for p in evidence.problems if "could not be read" not in p]
    results += [
        complete.result(f"every package the index lists is present ({len(packages)})"),
        checks["packages"].result(
            f"{checks['packages'].counted} packages open and every member matches its SHA-256"
        ),
        checks["readable"].result(
            f"{checks['readable'].counted} electronic copies and PDFs read as expected"
        ),
        evidence.result(
            f"every stored checksum and signature hash recomputed as intact in "
            f"{evidence.counted} records when they were archived",
            (
                f"{len(damaged)} stored checksums or hashes already differed in the system when "
                "archived: the archive keeps them as found; review them"
            )
            if len(damaged) == len(evidence.problems)
            else None,
            status=REVIEW if len(damaged) == len(evidence.problems) else FAILED,
        ),
    ]
    return results, index, records


# Records without a lot ----------------------------------------------------------------------


def _rows(path):
    with open(path, "rb") as lines:
        for line in lines:
            row = json.loads(line.decode("utf-8"))
            if not isinstance(row, dict):
                raise ValueError("expected a JSON object per line")
            yield row


def _digest(data, *, ascii_only=True):
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=ascii_only)
    return hashlib.sha256(raw.encode()).hexdigest()


def _snapshot_digest(row, *timestamps):
    """Match Django's millisecond projection of timestamps in signed and audited snapshots."""
    fields = row.copy()
    for name in timestamps:
        fields[name] = re.sub(r"(\.\d{3})\d{3}Z$", r"\1Z", fields[name])
    return _digest(fields)


def _content(label, row, evidence):
    """Frozen content uses the canonicalization in force when the record was signed.
    A periodic review hashes UTF-8 rather than the ASCII escapes of the other records."""
    if label == "validation.periodicreview":
        field, digest = "evidence", "evidence_sha256"
    elif label == "validation.useacceptance":
        field, digest = "configuration", "configuration_hash"
    elif label == "core.electronicsignature" or "content_hash" in row:
        field, digest = "content", "content_hash"
    else:
        return
    if row[field] is None and not row[digest] and label != "core.electronicsignature":
        return  # an unsigned draft
    if _digest(row[field], ascii_only=field != "evidence") != row[digest]:
        evidence.problem(f"{label} #{row['id']}: {field} differs from its stored hash")
    evidence.counted += 1


def _conclusion_digest(row):
    """Reproduce the signed fields of a concluded periodic review.

    The recorded opening time and full evidence are excluded from the signature.
    The signature includes the evidence checksum and uses Django's millisecond
    projection for non-integral UTC instants. The archive retains microseconds.
    """
    if not isinstance(row.get("evidence"), dict) or not isinstance(row.get("concluded_at"), str):
        return None
    fields = {k: v for k, v in row.items() if k not in ("opened_at", "evidence")}
    return _snapshot_digest(fields, "concluded_at")


class EquipmentLogCheck:
    """Reconcile the chronology with the source tables without retaining their contents."""

    def __init__(self, include_uses):
        self.include_uses = include_uses
        self.assets = {}
        self.plans = {}
        self.checks = {}
        self.entries = {}

    def source(self, label, row):
        pk = row["id"]
        if label == "laboratory.equipment":
            self.assets[pk] = row["asset_id"]
        elif label == PLAN:
            self.plans[pk] = row["equipment"]
        elif label == CHECK:
            self.checks[pk] = row["plan"]
            if row["corrects"] and self.checks.get(row["corrects"]) != row["plan"]:
                raise ValueError(f"check #{pk} corrects a different plan")
            self.entries[label, str(pk)] = (self.plans[row["plan"]], "check", row["checked_at"])
        elif label == READING:
            if row["entry"] and self.checks.get(row["entry"]) != row["plan"]:
                raise ValueError(f"reading #{pk} names a check on a different plan")
        elif label in ("laboratory.calibration", WORK):
            kind = "calibration" if label != WORK else row["kind"]
            if label == WORK and row["corrects"]:
                prior = self.entries.get((WORK, str(row["corrects"])))
                if not prior or prior[0] != row["equipment"]:
                    raise ValueError(f"work #{pk} corrects another instrument's record")
            self.entries[label, str(pk)] = (row["equipment"], kind, row["performed_at"])
        elif label == EQUIPMENT_USE:
            self.entries[label, str(pk)] = (row["equipment"], "use", row["used_at"])
        elif (
            label == "core.auditevent"
            and row["object_type"] == "laboratory.equipment"
            and row["action"] in ("equipment.out_of_service", "signed.approved")
        ):
            self.entries[label, pk] = (int(row["object_id"]), "service", row["occurred_at"])

    def check(self, path, count, complete):
        previous, last, total = 0, None, 0
        external_uses = set()
        for row in _rows(path):
            pk, at, kind = row["equipment"], row["at"], row["kind"]
            source, record = row["source"], row["id"]
            if (
                set(row) != {"equipment", "asset_id", "at", "kind", "source", "id"}
                or type(pk) is not int
                or self.assets[pk] != row["asset_id"]
                or LOG_SOURCES[kind] != source
                or not isinstance(record, str)
                or not at.endswith("Z")
            ):
                raise ValueError("invalid equipment log entry")
            moment = datetime.fromisoformat(at[:-1] + "+00:00")
            if pk < previous or (pk == previous and moment > last):
                raise ValueError("equipment log is out of order")
            previous, last = pk, moment
            total += 1
            if source == EQUIPMENT_USE and not self.include_uses:
                # The short selection has only the reference, never the work or its evidence.
                if not re.fullmatch(r"[1-9][0-9]*", record) or record in external_uses:
                    raise ValueError(f"invalid or repeated use reference #{record}")
                external_uses.add(record)
            elif self.entries.pop((source, record), None) != (pk, kind, at):
                complete.problem(f"equipment log differs from {source} #{record}")
        if self.entries or key(total) != key(count):
            complete.problem("equipment log is incomplete or differs from the index")


class LaboratoryCheck:
    """The tables are streamed. Keep ids for cross-references and digests for signed events,
    not the full history or file contents."""

    def __init__(self, root, present, schema):
        self.root = root
        self.present = present
        self.records = laboratory_records(schema)
        self.tables = self.records + LAB_HISTORY
        self.expected = {INDEX, SUMS, "README.txt", "verify_archive.py", "records.txt"}
        self.log = None
        if schema in WITH_LOG:
            self.log = EquipmentLogCheck(EQUIPMENT_USE in self.records)
            self.expected.add(EQUIPMENT_LOG)
        self.complete = Check("completeness")
        self.readable = Check("readable")
        self.evidence = Check("evidence")
        self.paths = {}
        self.held = {label: set() for label in (*self.tables, "accounts.user")}
        self.needed = {label: set() for label in self.held}
        self.signed_events = {}
        self.frozen = {}
        self.conclusions = {}
        self.attachments = {}
        self.work = {}
        self.proof_owners = {}
        self.signed_plans = {}
        self.observations = {}
        self.reports = {}

    def file(self, name, entry):
        """Derive the path from the schema and record id, never an uploaded filename."""
        if name not in self.present:
            self.complete.problem(f"{name} is missing")
            return None
        path = os.path.join(self.root, *name.split("/"))
        digest, size = sha256_of(path)
        if (name, digest, size) != (entry.get("path"), entry.get("sha256"), entry.get("size")):
            self.complete.problem(f"{name} does not match the size and SHA-256 in the archive")
            return None
        return path

    def attachment(self, label, row):
        pk = row["id"]
        name = f"files/{ATTACHMENTS[label]}-{pk}.bin"
        self.expected.add(name)
        data = row["content"]
        if self.file(name, data):
            if (data["sha256"], data["size"]) != (row["sha256"], row["size"]):
                self.evidence.problem(f"{name} differs from its stored checksum or size")
            self.evidence.counted += 1
        if label == "validation.rehearsalfile" and pk in self.attachments:
            parent, file = self.attachments.pop(pk)
            if parent != row["rehearsal"] or any(
                row[k] != file[k] for k in ("filename", "size", "sha256")
            ):
                self.evidence.problem(f"{name} differs from the accepted evidence")

    def use_proof(self, row, label, pk, owner):
        """Follow evidence ids only within the selection. Keep historical decisions as made."""
        if type(pk) is not int or pk < 1:
            raise ValueError(f"{EQUIPMENT_USE} #{row['id']} has an invalid {label} id")
        self.needed[label].add(pk)
        if pk in self.held[label] and self.proof_owners[label, pk] != owner:
            self.evidence.problem(
                f"{EQUIPMENT_USE} #{row['id']}: {label} #{pk} belongs to another subject"
            )
        self.evidence.counted += 1

    def equipment_use(self, row):
        """A work reference is a pair of strings. Never resolve it to another table."""
        if (
            row["reagent_lot"] is not None
            or any(type(row[k]) is not int or row[k] < 1 for k in ("equipment", "used_by"))
            or any(not isinstance(row[k], str) for k in ("context_type", "context_id"))
        ):
            raise ValueError(f"{EQUIPMENT_USE} #{row['id']} is not an equipment use")
        evidence = row["eligibility"]
        owner = (row["equipment"], None)
        self.use_proof(row, "laboratory.calibration", evidence["calibration"], owner)
        if self.log and "instrument_check" in evidence:
            check = evidence["instrument_check"]
            self.use_proof(row, PLAN, check["plan"], owner)
            if check["entry"] is not None:
                self.use_proof(row, CHECK, check["entry"], owner)
                if self.log.checks.get(check["entry"]) != check["plan"]:
                    self.evidence.problem(f"use #{row['id']} names a check on a different plan")
        if self.log and "equipment_work" in evidence:
            work = evidence["equipment_work"]
            self.use_proof(row, WORK, work["work"], owner)
            for field, table in (("check", CHECK), ("calibration", "laboratory.calibration")):
                if work[field] is not None:
                    self.use_proof(row, table, work[field], owner)
            if work["check"] is None and work["calibration"] is None:
                self.evidence.problem(f"use #{row['id']} has no evidence after work")
        for key in ("qualification", "method_qualification"):
            if key in evidence:
                self.use_proof(row, "laboratory.qualification", evidence[key], owner)
        # The bench records one event for the whole operation. Chamber use recorded
        # directly on a stability pull has no bench event or analyst qualification.
        if (
            "analyst" not in evidence
            and row["context_type"] == "stability.pull"
            and row["activity"] == "stability-storage"
        ):
            return
        analyst = evidence["analyst"]
        self.use_proof(
            row, "laboratory.qualification", analyst["qualification"], (None, row["used_by"])
        )
        if (analyst["user"], analyst["activity"]) != (row["used_by"], row["activity"]):
            self.evidence.problem(f"{EQUIPMENT_USE} #{row['id']} differs from its analyst evidence")
        context = f"{row['context_type']}:{row['context_id']}"
        self.work[row["id"]] = _digest([row["used_by"], context, row["activity"]])

    def use_event(self, row, subject):
        after = row["after"]
        uses = after["uses"]
        if (
            not isinstance(uses, list)
            or not uses
            or uses[0] != subject
            or any(type(pk) is not int or pk < 1 for pk in uses)
            or len(uses) != len(set(uses))
        ):
            raise ValueError(f"invalid equipment use list for event {row['id']}")
        digest = _digest([row["actor"], after["context"], after["activity"]])
        for pk in uses:
            # A mixed event retains its original list, including external reagent use ids.
            if pk not in self.held[EQUIPMENT_USE]:
                continue
            if self.work.pop(pk, None) != digest:
                self.evidence.problem(f"{EQUIPMENT_USE} #{pk} differs from event {row['id']}")
            self.evidence.counted += 1

    def history(self, label, row):
        """Every signature is bound to one signed event with the same actor and content."""
        kind, subject, pk = row["object_type"], row["object_id"], row["id"]
        if kind not in self.records:
            raise ValueError(f"{label} #{pk} names a record outside the archive")
        record_id = int(subject)
        self.needed[kind].add(record_id)
        if label == "core.auditevent":
            if self.log and kind == READING and row["action"] == "instrument_check.read":
                self.observation(row, READING, record_id)
            if (
                self.log
                and kind == CHECK
                and row["action"]
                in (
                    "instrument_check.recorded",
                    "instrument_check.corrected",
                )
            ):
                self.observation(row, CHECK, record_id)
            if (
                self.log
                and kind == "laboratory.equipment"
                and row["action"]
                in (
                    "equipment.work_recorded",
                    "equipment.work_corrected",
                )
            ):
                if row["after"]["equipment"] != record_id:
                    self.evidence.problem(f"event #{pk} refers to work on a different instrument")
                self.observation(row, WORK, row["after"]["id"])
            if kind == EQUIPMENT_USE and row["action"] == "resource.used":
                self.use_event(row, record_id)
            if row["action"].startswith("signed."):
                self.signed_events[pk] = (
                    kind,
                    subject,
                    row["actor"],
                    row["action"],
                    _digest(row["after"]),
                )
            return
        content = mapping(row["content"])
        digest = _digest(content)
        signed = (kind, subject, row["signer"], "signed." + row["meaning"], digest)
        if self.signed_events.pop(row["audit_event"], None) != signed or (
            content.get("revision") != row["revision"]
        ):
            self.evidence.problem(f"signature #{pk} does not match its signed event")
        if kind == PLAN and row["meaning"] == "approved":
            if self.signed_plans.pop(record_id, None) != digest:
                self.evidence.problem(f"check plan #{record_id} differs from the signed copy")
            self.evidence.counted += 1
        if kind in FROZEN_FIELDS:
            meaning, fields = FROZEN_FIELDS[kind]
            if row["meaning"] == meaning:
                expected = self.frozen.pop((kind, record_id), None)
                if content.get("id") != record_id or expected != _digest(
                    {field: content.get(field) for field in fields}
                ):
                    self.evidence.problem(
                        f"{kind} #{subject}: evidence differs from the signed copy"
                    )
                self.evidence.counted += 1
        if kind == "validation.periodicreview" and row["meaning"] == "concluded":
            expected = self.conclusions.pop(record_id, None)
            if expected != digest:
                self.evidence.problem(
                    f"{kind} #{subject}: review or evidence differs from its signed conclusion"
                )

    def observation(self, event, label, pk):
        """Match the immutable entry to its attributed event, including any new upload."""
        after = event["after"].copy()
        if label == WORK and "sha256" in after:
            file = tuple(after.pop(k) for k in ("filename", "sha256", "size"))
            if self.reports.pop(after["report"], None) != file:
                self.evidence.problem(f"service report differs from event #{event['id']}")
        actor = "read_by" if label == READING else "recorded_by"
        if (
            self.observations.pop((label, pk), None) != _digest(after)
            or after[actor] != event["actor"]
        ):
            self.evidence.problem(f"{label} #{pk} differs from its audit event")
        self.evidence.counted += 1

    def row(self, label, row, links):
        if self.log:
            self.log.source(label, row)
        if label == PLAN and row["approved_at"] is not None:
            self.signed_plans[row["id"]] = _snapshot_digest(row, "created_at", "approved_at")
        if label in (WORK, CHECK):
            at = "performed_at" if label == WORK else "checked_at"
            self.observations[label, row["id"]] = _snapshot_digest(row, at, "recorded_at")
        if label == READING:
            # A reading is audited at capture. A check can claim it only afterwards.
            self.observations[label, row["id"]] = _snapshot_digest(row | {"entry": None}, "read_at")
        if label == SERVICE_REPORT:
            self.reports[row["id"]] = (row["filename"], row["sha256"], row["size"])
        if label in FROZEN_FIELDS:
            meaning, fields = FROZEN_FIELDS[label]
            if row["state"] == meaning or (
                label == "validation.useacceptance" and row["state"] == "superseded"
            ):
                self.frozen[label, row["id"]] = _digest({field: row[field] for field in fields})
        for field, target in links.items():
            if field == "events":
                self.needed[target].update(row[field])
            elif row[field] is not None:
                self.needed[target].add(row[field])
        if EQUIPMENT_USE in self.held and label in (
            "laboratory.calibration",
            "laboratory.qualification",
            PLAN,
            WORK,
        ):
            self.proof_owners[label, row["id"]] = (row["equipment"], row.get("user"))
        if label == CHECK and EQUIPMENT_USE in self.held:
            self.proof_owners[label, row["id"]] = (self.log.plans[row["plan"]], None)
        if label == "laboratory.qualification":
            self.needed["laboratory.trainingrecord"].update(row["training"])
        elif label == EQUIPMENT_USE:
            self.equipment_use(row)
        elif label == "validation.periodicreview" and row["state"] == "concluded":
            # A conclusion freezes the review. Later actions revise separate findings.
            # Its signature carries only the checksum of the evidence, verified below.
            self.conclusions[row["id"]] = _conclusion_digest(row)
        elif label == "validation.rehearsal" and row["evidence"] is not None:
            for file in row["evidence"]:
                self.attachments[file["id"]] = (row["id"], file)
        elif label in ATTACHMENTS:
            self.attachment(label, row)
        elif label in ("core.auditevent", "core.electronicsignature"):
            self.history(label, row)
        _content(label, row, self.evidence)

    def table(self, table):
        label = table["type"]
        name = f"records/{label}.jsonl"
        self.expected.add(name)
        path = self.file(name, table)
        if not path:
            return
        self.paths[label] = path
        fields = {field["name"] for field in table["fields"]}
        if "id" not in fields or len(fields) != len(table["fields"]):
            raise ValueError(f"{name} has an invalid field list")
        links = {
            field["name"]: field["references"]
            for field in table["fields"]
            if field.get("references") in self.held
        }
        previous = None
        for row in _rows(path):
            pk = row["id"]
            if label == "core.auditevent":
                if not isinstance(pk, str) or str(uuid.UUID(pk)) != pk:
                    raise ValueError(f"{name} has an invalid event id")
            elif type(pk) is not int or pk <= 0:
                raise ValueError(f"{name} has an invalid record id")
            if previous is not None and pk <= previous:
                raise ValueError(f"{name} has a duplicate or out-of-order id")
            previous = pk
            if set(row) != fields:
                raise ValueError(f"{label} #{pk} has missing or unexpected fields")
            self.held[label].add(pk)
            self.row(label, row, links)
            self.readable.counted += 1
        count = len(self.held[label])
        if key(count) != key(table["count"]):
            self.complete.problem(f"{label} holds {count} records, expected {table['count']}")

    def check(self, index):
        auxiliary = self.expected - {INDEX, SUMS}
        if (
            len(index["files"]) != len(auxiliary)
            or {e["path"] for e in index["files"]} != auxiliary
        ):
            raise ValueError("the archive needs its instructions, checker and text copy")
        log_path = None
        for entry in index["files"]:
            path = self.file(entry["path"], entry)
            if entry["path"] == EQUIPMENT_LOG:
                log_path, log_count = path, entry["count"]
            if path and entry["path"] == "records.txt":
                with open(path, encoding="utf-8") as copy:
                    for _ in copy:
                        pass  # Decode the text without keeping the entire copy in memory.
        meta = index["archive"]
        if not meta["purpose"].strip() or str(uuid.UUID(meta["id"])) != meta["id"]:
            raise ValueError("missing purpose or invalid archive id")
        people = self.held["accounts.user"]
        for person in [meta["operator"], *index["people"]]:
            if set(person) != {"id", "name", "username"} or type(person["id"]) is not int:
                raise ValueError("the directory of people has unexpected fields or ids")
        people.update(person["id"] for person in index["people"])
        if len(people) != len(index["people"]):
            self.complete.problem("the directory of people contains duplicate ids")
        if [table["type"] for table in index["tables"]] != list(self.tables):
            raise ValueError("the list of laboratory tables is incomplete or out of order")
        for table in index["tables"]:
            self.table(table)
        if self.log and log_path:
            self.log.check(log_path, log_count, self.complete)
            self.paths[EQUIPMENT_LOG] = log_path
        total = sum(len(self.held[label]) for label in self.records)
        if not total or key(total) != key(index["records"]):
            self.complete.problem("the total of the laboratory records differs from the index")
        for label in self.needed:
            missing = self.needed[label] - self.held[label]
            if missing:
                self.complete.problem(f"{label} lacks {len(missing)} referenced records")
        if self.attachments:
            self.complete.problem(f"{len(self.attachments)} accepted rehearsal files are missing")
        if self.signed_events:
            self.complete.problem(f"{len(self.signed_events)} signed events lack their signatures")
        if self.signed_plans:
            self.complete.problem(f"{len(self.signed_plans)} approved check plans lack signatures")
        if self.observations or self.reports:
            self.complete.problem(
                "instrument checks, readings, work or service reports lack audit events"
            )
        if self.work:
            self.complete.problem(f"{len(self.work)} equipment uses lack their work event")
        for label, pk in self.frozen:
            self.complete.problem(
                f"{label} #{pk} lacks a signature for '{FROZEN_FIELDS[label][0]}'"
            )
        for pk in self.conclusions:
            self.complete.problem(f"validation.periodicreview #{pk} lacks its signed conclusion")
        for extra in sorted(self.present - self.expected):
            self.complete.problem(f"{extra} is in the folder but not in the index")

    def results(self, index):
        try:
            self.check(index)
        except (KeyError, TypeError, ValueError, OSError, AttributeError, RecursionError) as error:
            self.readable.problem(f"laboratory archive cannot be read: {error}")
            return [
                self.complete.skip("not checked in full: the archive cannot be read"),
                self.readable.result(""),
                self.evidence.skip("not checked in full: the archive cannot be read"),
            ], self.paths
        checked = "frozen content, signatures and files"
        if EQUIPMENT_USE in self.held:
            checked += ", including equipment use evidence"
        return [
            self.complete.result(
                "all laboratory tables, attached files and references are present"
            ),
            self.readable.result(
                f"{self.readable.counted} laboratory records and history entries read"
            ),
            self.evidence.result(
                f"{self.evidence.counted} checks of {checked}",
                status=REVIEW,
            ),
        ], self.paths


def _compare_use_references(earlier, later, retained):
    """Only the compact log can account for uses when the full use table was omitted."""
    old = {
        row["id"]: (row["equipment"], row["at"])
        for row in _rows(earlier[EQUIPMENT_LOG])
        if row["kind"] == "use"
    }
    for row in _rows(later[EQUIPMENT_LOG]):
        if row["kind"] == "use" and row["id"] in old:
            if old.pop(row["id"]) != (row["equipment"], row["at"]):
                retained.problem(f"equipment use reference #{row['id']} changed")
    if old:
        retained.problem(f"{len(old)} earlier equipment use references are missing")


def _compare_laboratory(before, earlier, after, later):
    """Walk the two ordered sequences together. New rows are allowed; loss is a failure."""
    retained, changed = Check("retained"), Check("changed values")
    try:
        now = {person["id"]: person for person in after["people"]}
        for person in before["people"]:
            if person["id"] not in now:
                retained.problem(f"person #{person['id']} is missing")
            elif now[person["id"]] != person:
                changed.problem(f"person #{person['id']} has changed names")
        if before["schema"] in (LOG_LAB, LAB_SCHEMA):
            _compare_use_references(earlier, later, retained)
        previous = laboratory_records(before["schema"])
        added_events = set()
        if before["schema"] != after["schema"]:
            # A review lists only the events in the selection. An upgrade can expose
            # more of that same review, but must keep all the original links intact.
            added_events = {
                row["id"]
                for row in _rows(later["core.auditevent"])
                if row["object_type"] not in previous
            }
        for label in previous + LAB_HISTORY:
            fixed = (
                label in LAB_HISTORY
                or label in ATTACHMENTS
                or label in (EQUIPMENT_USE, WORK, CHECK)
            )
            rows = _rows(later[label])
            current = next(rows, None)
            for old in _rows(earlier[label]):
                pk = old["id"]
                while current and current["id"] < pk:
                    current = next(rows, None)
                if not current or pk != current["id"]:
                    retained.problem(f"{label} #{pk} is missing")
                    continue
                if added_events and label == "core.auditreview":
                    current["events"] = [e for e in current["events"] if e not in added_events]
                for field, value in old.items():
                    if field not in current:
                        retained.problem(f"{label} #{pk} no longer holds {field}")
                    elif key(value) != key(current[field]):
                        # Approval and first assignment are the only edits to these rows.
                        frozen = fixed
                        if label == PLAN:
                            frozen = old["approved_at"] is not None or field not in (
                                "approved_at",
                                "revision",
                            )
                        elif label == READING:
                            frozen = field != "entry" or value is not None
                        target = retained if frozen else changed
                        target.problem(f"{label} #{pk} {field} changed")
                retained.counted += 1
            rows.close()
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
        retained.problem(f"cannot compare the laboratory archives: {error}")
    return [
        retained.result(f"{retained.counted} earlier records and their history retained"),
        changed.result("no earlier record values changed", status=REVIEW),
    ]


# Comparison with an earlier archive --------------------------------------------------------


def _records_of(record):
    """Every record in an electronic copy by (type, id), with its fields and part (``lot`` for
    the lot's own records, ``referenced`` for configuration as it stood at the export)."""
    found = {}
    for section in sequence(record.get("sections")):
        section = mapping(section)
        for item in sequence(section.get("records")):
            item = mapping(item)
            found[(str(section.get("type")), str(item.get("id")))] = (
                mapping(item.get("fields")),
                section.get("part"),
            )
    return found


def _fixed_of(record, name):
    return {
        str(mapping(item).get("id")): mapping(mapping(item).get("fields"))
        for item in sequence(record.get(name))
    }


def _files_of(record):
    """Stored files by the record holding them and their SHA-256 (not by path, which names the
    file as the export of the time chose to)."""
    found = {}
    for entry in sequence(record.get("files")):
        entry = mapping(entry)
        found[(str(entry.get("record")), str(entry.get("sha256")))] = entry.get("path")
    return found


def _compare_lot(number, before, after, kept, changed):
    records_after = _records_of(after)
    configuration = set()
    for (kind, pk), (fields, part) in sorted(_records_of(before).items()):
        if part == "referenced":
            configuration.add((kind, pk))
        if (kind, pk) not in records_after:
            # Configuration is added as it stands at each export, through the lot's current
            # links: it can drop out without anything being lost.
            target = changed if part == "referenced" else kept
            target.problem(f"lot {number}: {kind} {pk} is no longer in the record")
            continue
        later = records_after[(kind, pk)][0]
        for name in sorted(n for n in fields if n not in later):
            target = changed if part == "referenced" else kept
            target.problem(f"lot {number}: {kind} {pk} no longer holds {name}")
        for name in sorted(n for n in fields if n in later and key(fields[n]) != key(later[n])):
            changed.problem(f"lot {number}: {kind} {pk} {name} changed")
    for name, what in FIXED.items():
        fixed_after = _fixed_of(after, name)
        for pk, fields in sorted(_fixed_of(before, name).items()):
            signed = (str(fields.get("object_type")), str(fields.get("object_id")))
            if pk not in fixed_after:
                target = changed if signed in configuration else kept
                target.problem(f"lot {number}: {what} {pk} is no longer in the record")
            elif key(fields) != key({n: fixed_after[pk].get(n) for n in fields}) or any(
                n not in fixed_after[pk] for n in fields
            ):
                kept.problem(f"lot {number}: {what} {pk} differs")
    files_after = _files_of(after)
    for (holder, digest), path in sorted(_files_of(before).items()):
        if (holder, digest) not in files_after:
            kept.problem(f"lot {number}: file {path} of {holder} is missing or differs")


def compare(earlier_records, later_records, later_listed=()):
    """What the earlier archive held that the later one no longer holds unchanged.

    Every lot, every record of a lot, every field of those records, every signature, audit
    event and audit review, and every stored file must still be there, and signatures, audit
    events, audit reviews and files unchanged: anything else fails. Values that changed in a
    lot's records (its state and revision as work continues, for one) and configuration that
    changed or is no longer referenced are listed for review: across an upgrade with no work in
    between, there should be none.
    """
    kept, changed = Check("retained"), Check("changed values")
    listed = {key(lot_id) for lot_id in later_listed}
    for lot_id, (entry, before) in sorted(earlier_records.items()):
        number = mapping(entry.get("lot")).get("number")
        if lot_id not in later_records:
            if lot_id in listed:
                kept.problem(f"lot {number}: its package in the later archive cannot be read")
            else:
                kept.problem(f"lot {number} is not in the later archive")
            continue
        try:
            _compare_lot(number, before, later_records[lot_id][1], kept, changed)
        except Exception as error:  # malformed copies are a finding, not a crash
            kept.problem(f"lot {number} cannot be compared: {error!r}")
            continue
        kept.counted += 1
    return [
        kept.result(
            f"every lot, record, signature, audit event and file of the {kept.counted} lots in "
            "the earlier archive is still there unchanged"
        ),
        changed.result(
            "no value of a record changed since the earlier archive",
            f"{len(changed.problems)} values changed since the earlier archive: review each "
            "(expected where work continued; across an upgrade with no work between, none)",
            status=REVIEW,
        ),
    ]


# Report ------------------------------------------------------------------------------------


def overall(checks):
    statuses = {c["status"] for c in checks}
    if statuses & {FAILED, NOT_CHECKED}:
        return FAILED
    return REVIEW if REVIEW in statuses else PASSED


def build_report(root, earlier=None):
    checks, index, records = check_archive(root)
    report = {
        "format": REPORT_FORMAT,
        "checked_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),  # noqa: UP017
        "checker": "verify_archive.py (Python standard library only)",
        "python": sys.version.split()[0],
        "archive": os.path.abspath(root),
        "archive_id": mapping(mapping(index).get("archive")).get("id"),
        "index_sha256": sha256_of(os.path.join(root, INDEX))[0] if index is not None else None,
        "checks": checks,
    }
    if earlier is not None:
        before_checks, before_index, before_records = check_archive(earlier)
        report["earlier"] = {
            "archive": os.path.abspath(earlier),
            "archive_id": mapping(mapping(before_index).get("archive")).get("id"),
            "result": overall(before_checks),
            "checks": before_checks,
        }
        if index is None or before_index is None:
            report["checks"].append(
                Check("retained").skip("not compared: an archive has no readable index")
            )
        else:
            if overall(before_checks) == FAILED:
                failed = Check("earlier archive")
                failed.problem("the earlier archive fails its own checks (listed in 'earlier')")
                report["checks"].append(failed.result(""))
            versions = (before_index["schema"], index["schema"])
            upgrade = any(
                versions[0] in line
                and versions[1] in line
                and line.index(versions[0]) < line.index(versions[1])
                for line in UPGRADES
            )
            if index["schema"] != before_index["schema"] and not upgrade:
                mismatch = Check("retained")
                if index["schema"] in LAB_SCHEMAS and before_index["schema"] in LAB_SCHEMAS:
                    mismatch.problem(
                        "Compare the same laboratory selection. Use --equipment-uses on both "
                        "exports or on neither."
                    )
                else:
                    mismatch.problem("Compare two lot archives or two laboratory archives.")
                report["checks"].append(mismatch.result(""))
            elif index["schema"] in LAB_SCHEMAS:
                if FAILED in (overall(checks), overall(before_checks)):
                    report["checks"].append(
                        Check("retained").skip("not compared: an archive failed its checks")
                    )
                else:
                    report["checks"] += _compare_laboratory(
                        before_index, before_records, index, records
                    )
            else:
                later_listed = [mapping(p.get("lot")).get("id") for p in index["packages"]]
                report["checks"] += compare(before_records, records, later_listed)
    report["result"] = overall(report["checks"])
    return report


def summary_lines(report):
    marks = {PASSED: "ok", FAILED: "FAILED", REVIEW: "REVIEW", NOT_CHECKED: "not checked"}
    lines = []
    for check in report["checks"]:
        lines.append(f"[{marks[check['status']]}] {check['check']}: {check['summary']}")
        for problem in check["problems"][:LISTED]:
            lines.append(f"    - {problem}")
        hidden = check["problem_count"] - min(len(check["problems"]), LISTED)
        if hidden > 0:
            lines.append(f"    ... and {hidden} more (all are in the report)")
    return lines


def verdict(report):
    return {
        PASSED: "The archive passed every check.",
        REVIEW: "Nothing failed, but the findings marked REVIEW need a person's review before "
        "the archive is relied on.",
        FAILED: "The archive check FAILED: do not rely on this archive until it is explained.",
    }[report["result"]]


def report_bytes(report):
    return (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def report_problem(path, archive, earlier=None):
    """Why a report cannot be written at ``path``, or None: it must be a new file outside the
    archive, which holds only the files its checksums list."""
    if os.path.lexists(path):
        return f"{path} already exists; nothing is overwritten."
    folder = os.path.realpath(os.path.dirname(os.path.abspath(path)))
    for location in (archive, earlier):
        if location is None:
            continue
        root = os.path.realpath(location)
        if folder == root or folder.startswith(root + os.sep):
            return (
                f"Write the report outside the archive ({location}): it holds only its own files."
            )
    return None


def write_report(path, report):
    """Write the report to a new file; an existing file is never overwritten."""
    data = report_bytes(report)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(data)
    return hashlib.sha256(data).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="verify_archive.py", description="Check a lot or laboratory archive."
    )
    parser.add_argument("archive", help="The archive folder (holding archive.json).")
    parser.add_argument("--earlier", help="An earlier archive whose records must all be kept.")
    parser.add_argument("--report", help="New file for the report (JSON), outside the archive.")
    options = parser.parse_args(argv)
    if options.report:
        problem = report_problem(options.report, options.archive, options.earlier)
        if problem:
            print(problem, file=sys.stderr)
            return 1
    report = build_report(options.archive, options.earlier)
    for line in summary_lines(report):
        print(line)
    if options.report:
        print(f"Report {options.report}: SHA-256 {write_report(options.report, report)}.")
    print(verdict(report))
    return EXIT[report["result"]]


if __name__ == "__main__":
    sys.exit(main())
