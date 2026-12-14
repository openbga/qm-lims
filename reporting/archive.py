"""An archive of lot records, to keep outside the system and check without it.

``write_archive`` exports the record package of every selected lot (``lot_record``: the printed
copy, the electronic copy and the stored files, each export recorded in the lot's audit trail as
when it is downloaded) into a new folder, then writes a copy of the checker
(``verify_archive.py``, from ``archive_check``), a ``README.txt``, the index ``archive.json`` and
a ``SHA256SUMS`` list of every other file. The index is written only once every package is in
place, so a folder without one is an archive that was not finished.

Each package is read in its own snapshot, one lot after another; a lot received after the
selection is not in the archive. The folder and its files are readable by their owner only:
they hold the laboratory's records, including people's names.
"""

import hashlib
import json
import os
import uuid
import zipfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from quality.models import Lot, LotState

from . import archive_check, lot_record

CHUNK = 1024 * 1024
CHECKER = "verify_archive.py"
README = "README.txt"


class ArchiveError(Exception):
    """The archive could not be written; the message says what happened and what to do."""


def operator_of(username, *, records="lot records"):
    """The active account that exports the records: it must hold a role that reads the audit
    trail, as the record includes it."""
    user = get_user_model().objects.filter(username=username, is_active=True).first()
    if user is None:
        raise ArchiveError(f"No active account is named {username!r}.")
    try:
        lot_record.require_exporter(user)
    except PermissionDenied as error:
        roles = ", ".join(lot_record.EXPORT_ROLES)
        raise ArchiveError(
            f"{username} cannot export {records}: it needs one of the roles {roles}."
        ) from error
    return user


def select_lots(*, numbers=None, states=None):
    """The (id, number) of the lots to archive, in number order: the lots named, or the lots
    in the states given, or every lot."""
    lots = Lot.objects.all()
    if numbers:
        numbers = sorted(set(numbers))
        found = set(lots.filter(number__in=numbers).values_list("number", flat=True))
        unknown = [n for n in numbers if n not in found]
        if unknown:
            raise ArchiveError(f"No lot is numbered {', '.join(unknown)}.")
        lots = lots.filter(number__in=numbers)
    if states:
        unknown = sorted(set(states) - set(LotState.values))
        if unknown:
            raise ArchiveError(
                f"Unknown lot state {', '.join(unknown)}: use {', '.join(LotState.values)}."
            )
        lots = lots.filter(state__in=states)
    return list(lots.order_by("number", "pk").values_list("pk", "number"))


def _new_file(path):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    return os.fdopen(descriptor, "wb")


def _write(path, data):
    with _new_file(path) as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def _sync_folder(path):
    """Write the folder's entries out to disk (where the platform allows opening a folder)."""
    try:
        descriptor = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


def _copy(source, path):
    """Copy an open package file to ``path``; return its size and SHA-256 as written."""
    digest, size = hashlib.sha256(), 0
    with _new_file(path) as handle:
        for chunk in iter(lambda: source.read(CHUNK), b""):
            handle.write(chunk)
            digest.update(chunk)
            size += len(chunk)
        handle.flush()
        os.fsync(handle.fileno())
    return size, digest.hexdigest()


def _lot_of(package):
    """The lot as the package's electronic copy describes it, at the instant it was read."""
    package.file.seek(0)
    with zipfile.ZipFile(package.file) as archive:
        name = next(n for n in archive.namelist() if n.endswith("/record.json"))
        lot = json.loads(archive.read(name))["export"]["lot"]
    package.file.seek(0)
    return lot


def readme(index):
    meta, selection = index["archive"], index["selection"]
    return f"""ARCHIVE OF LOT RECORDS
{meta["application"]["name"]} {meta["application"]["version"]}

Archive {meta["id"]}, written from {meta["started_at"]} to {meta["finished_at"]}
by {meta["operator"]["name"]} ({meta["operator"]["username"]}).
Purpose: {meta["purpose"]}
Lots: {selection["lots_selected"]} of the {selection["lots_in_system"]} in the system when selected.

What is here
  archive.json       The index: the selection and, for each lot, its package with its size
                     and SHA-256.
  lots/*.zip         One package per lot. Each holds record.pdf (the printed copy),
                     record.json (the electronic copy, schema oq.lot-record/1), the stored
                     files (raw data, issued certificates) byte for byte, manifest.json and
                     its own SHA256SUMS.
  verify_archive.py  The check of this archive. It needs Python 3.10 or later and nothing
                     else: no database, no application, no network.
  SHA256SUMS         The SHA-256 of every other file in this folder.

How to check it
  python3 verify_archive.py .
  python3 verify_archive.py . --report ../check-YYYYMMDD.json  (keeps the report as evidence,
                     outside this folder, which holds only the files SHA256SUMS lists)
  python3 verify_archive.py . --earlier ../an-earlier-archive (after an upgrade: everything
                     the earlier archive held must still be here unchanged)
  sha256sum -c SHA256SUMS, and in each package sha256sum -c SHA256SUMS, also work.
  Exit status: 0 passed, 2 nothing failed but findings need review, 1 failed.

The check fails if a package is missing or added, a file differs from its SHA-256, a package
does not open, an electronic copy is not the record of its lot or a PDF lacks the structure a
reader needs. Add nothing to this folder: a file not in SHA256SUMS fails the check. Open some
printed copies in a PDF reader as well: the check proves the files are complete and unchanged,
not that every page reads as intended.

These are the laboratory's records, with people's names: keep them as the laboratory's
procedure for records says, in more than one place, and readable by those allowed to only.
"""


def write_archive(*, output, operator, purpose, numbers=None, states=None, progress=None):
    """Write the archive into the new folder ``output``; return its index."""
    try:
        purpose = lot_record.clean_purpose(purpose)
    except lot_record.ExportError as error:
        raise ArchiveError(str(error)) from error
    root = Path(output)
    if os.path.lexists(root):
        raise ArchiveError(f"{root} already exists. Choose a new folder; nothing is overwritten.")
    started_at = timezone.now()
    in_system = Lot.objects.count()
    selection = select_lots(numbers=numbers, states=states)
    if not selection:
        raise ArchiveError("No lot matches the selection: nothing to archive.")
    try:
        root.mkdir(mode=0o700)
        (root / "lots").mkdir(mode=0o700)
    except OSError as error:
        raise ArchiveError(f"Cannot create {root}: {error.strerror}.") from error

    packages = []
    try:
        for pk, number in selection:
            package = lot_record.export_lot_record(actor=operator, lot_pk=pk, purpose=purpose)
            try:
                lot = _lot_of(package)
                name = f"lots/{pk}-{package.filename}"
                size, digest = _copy(package.file, root / name)
            finally:
                package.file.close()
            if (size, digest) != (package.size, package.sha256):
                raise ArchiveError(f"The package of lot {number} changed while it was written.")
            summary = package.summary
            packages.append(
                {
                    "path": name,
                    "size": size,
                    "sha256": digest,
                    "lot": lot,
                    "export_id": package.export_id,
                    "record_json_sha256": summary["record_json_sha256"],
                    "record_pdf_sha256": summary["record_pdf_sha256"],
                    "records": summary["records"],
                    "audit_events": summary["audit_events"],
                    "signatures": summary["signatures"],
                    "files": summary["files"],
                    "checks_differ": summary["checks_differ"],
                }
            )
            if progress:
                progress(packages[-1])

        index = {
            "schema": archive_check.INDEX_SCHEMA,
            "archive": {
                "id": str(uuid.uuid4()),
                "started_at": lot_record.iso(started_at),
                "finished_at": lot_record.iso(timezone.now()),
                "operator": {
                    "username": operator.get_username(),
                    "name": operator.get_full_name() or operator.get_username(),
                },
                "purpose": purpose,
                "application": {
                    **lot_record.application(),
                    "revision": (
                        os.environ.get("SOURCE_REVISION")
                        or os.environ.get("RENDER_GIT_COMMIT")
                        or ""
                    ).strip()[:80],
                },
            },
            "selection": {
                "lots": sorted(set(numbers)) if numbers else None,
                "states": sorted(set(states)) if states else None,
                "lots_selected": len(selection),
                "lots_in_system": in_system,
                "selected_at": lot_record.iso(started_at),
            },
            "packages": packages,
            "conventions": {
                "moments": "ISO 8601 in UTC.",
                "packages": "Each package is the lot's record as exported by the application "
                "(schema oq.lot-record/1), read in its own snapshot.",
                "audit": "Each package's export is in the lot's audit trail "
                "(lot.record_exported) with its export_id and SHA-256.",
            },
            "verify": f"python3 {CHECKER} .",
        }
        finish_archive(root, index, readme(index))
    except Exception as error:  # the exports done are recorded: say so, whatever failed
        detail = (error.strerror if isinstance(error, OSError) else str(error)) or repr(error)
        raise ArchiveError(
            f"The archive in {root} is not finished ({detail}). {len(packages)} of "
            f"{len(selection)} lot records were exported, each recorded in its lot's audit "
            "trail. Remove the folder and run again."
        ) from error
    return index


def finish_archive(root, index, instructions):
    """Put the standalone check, instructions and checksums in place, then the index."""
    source = Path(archive_check.__file__).read_bytes()
    files = {CHECKER: _write(root / CHECKER, source)}
    files[README] = _write(root / README, instructions.encode())
    index.setdefault("files", []).extend({"path": k, **v} for k, v in sorted(files.items()))
    index_bytes = archive_check.report_bytes(index)
    # SHA256SUMS first, the index last: a folder without its index is unfinished.
    present, odd = archive_check.files_under(root)
    if odd:
        raise ArchiveError(f"{root} holds something other than files: {odd[0]}")
    sums = {name: archive_check.sha256_of(root / name)[0] for name in present}
    sums[archive_check.INDEX] = hashlib.sha256(index_bytes).hexdigest()
    _write(
        root / archive_check.SUMS,
        "".join(f"{d}  {n}\n" for n, d in sorted(sums.items())).encode(),
    )
    _write(root / archive_check.INDEX, index_bytes)
    _sync_folder(root)
