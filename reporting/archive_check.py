"""Check an archive of lot records without OpenBGA QM LIMS.

An archive (written by ``manage.py archive_records``) is a folder holding one record package
per lot (``lots/*.zip``, each the lot's printed copy, electronic copy and stored files with
their own SHA256SUMS), an index (``archive.json``), a ``SHA256SUMS`` list of every other file
and a copy of this file as ``verify_archive.py``. The check reads only the folder: it needs no
database, no application and no network, so it can be run throughout the retention period and
after the system is retired.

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
import zipfile
from datetime import datetime, timezone

INDEX = "archive.json"
SUMS = "SHA256SUMS"
INDEX_SCHEMA = "oq.record-archive/1"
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
    """Check the archive in folder ``root``. Return (checks, index, records by lot)."""
    names = ("index", "checksums", "completeness", "packages", "readable", "evidence")
    checks = {name: Check(name) for name in names}
    complete = checks["completeness"]
    records = {}
    index = _read_index(root, checks["index"])
    results = [
        checks["index"].result(
            f"{INDEX} is an archive index ({INDEX_SCHEMA})", "the archive has no readable index"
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
    for name in present:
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


def report_problem(path, archive):
    """Why a report cannot be written at ``path``, or None: it must be a new file outside the
    archive, which holds only the files its checksums list."""
    if os.path.lexists(path):
        return f"{path} already exists; nothing is overwritten."
    folder = os.path.realpath(os.path.dirname(os.path.abspath(path)))
    root = os.path.realpath(archive)
    if folder == root or folder.startswith(root + os.sep):
        return f"Write the report outside the archive ({archive}): it holds only its own files."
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
        prog="verify_archive.py", description="Check an archive of lot records."
    )
    parser.add_argument("archive", help="The archive folder (holding archive.json).")
    parser.add_argument("--earlier", help="An earlier archive whose records must all be kept.")
    parser.add_argument("--report", help="New file for the report (JSON), outside the archive.")
    options = parser.parse_args(argv)
    if options.report:
        problem = report_problem(options.report, options.archive)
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
