"""An archive of lot records: what it holds, its check without the system, and the comparison
with an earlier archive after an upgrade."""

import ast
import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import zipfile

import pytest
from django.core.management import CommandError, call_command

from core.models import AuditEvent
from quality.models import Lot
from reporting import archive, archive_check, lot_record
from reporting.render import RenderError
from tests.test_integrated_journey import integrated  # noqa: F401 - the fixture is used by name
from tests.test_lot_record_export import (  # noqa: F401 - the fixture is used by name
    alter_raw_file,
    person,
    released,
)

pytestmark = pytest.mark.django_db(transaction=True)
PURPOSE = "Synthetic yearly archive ARC-SYN-001"


def write(data, folder, *extra, stdout=None):
    output = stdout or io.StringIO()
    call_command(
        "archive_records",
        "--output",
        str(folder),
        "--operator",
        data["people"]["auditor"].username,
        "--purpose",
        PURPOSE,
        *extra,
        stdout=output,
    )
    return output.getvalue()


def index_of(folder):
    return json.loads((folder / "archive.json").read_text())


def statuses(report):
    return {c["check"]: c["status"] for c in report["checks"]}


def problems(report, name):
    return next(c for c in report["checks"] if c["check"] == name)["problems"]


def reseal(folder):
    """Recompute the archive's own SHA256SUMS, as someone altering it would."""
    names = [p for p in archive_check.files_under(folder)[0] if p != "SHA256SUMS"]
    sums = "".join(f"{archive_check.sha256_of(folder / n)[0]}  {n}\n" for n in names)
    (folder / "SHA256SUMS").write_text(sums)


def test_the_archive_holds_every_lot_and_passes_its_check(released, tmp_path):  # noqa: F811
    folder = tmp_path / "archive"
    before = AuditEvent.objects.filter(action=lot_record.EXPORT_ACTION).count()
    printed = write(released, folder)

    index = index_of(folder)
    lots = list(Lot.objects.order_by("number").values_list("pk", "number"))
    assert len(lots) == 2
    assert index["schema"] == "oq.record-archive/1"
    assert index["selection"]["lots_selected"] == index["selection"]["lots_in_system"] == 2
    assert [(p["lot"]["id"], p["lot"]["number"]) for p in index["packages"]] == lots
    assert index["archive"]["operator"]["username"] == "synthetic_auditor"
    assert index["archive"]["purpose"] == PURPOSE
    assert archive_check.files_under(folder) == (
        sorted(
            ["README.txt", "SHA256SUMS", "archive.json", "verify_archive.py"]
            + [p["path"] for p in index["packages"]]
        ),
        [],
    )
    # The checker copied into the archive is the application's own check, byte for byte.
    assert (folder / "verify_archive.py").read_bytes() == open(archive_check.__file__, "rb").read()

    # Each package is the lot's record export, recorded in its audit trail as a download is.
    events = AuditEvent.objects.filter(action=lot_record.EXPORT_ACTION)
    assert events.count() == before + 2
    for package in index["packages"]:
        data = (folder / package["path"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == package["sha256"]
        event = events.get(object_id=str(package["lot"]["id"]))
        assert event.after["export_id"] == package["export_id"]
        assert event.after["package_sha256"] == package["sha256"]
        assert event.reason == PURPOSE
        with zipfile.ZipFile(io.BytesIO(data)) as packed:
            name = next(n for n in packed.namelist() if n.endswith("/record.json"))
            record = json.loads(packed.read(name))
        assert record["export"]["lot"] == package["lot"]
    released_entry = next(p for p in index["packages"] if p["lot"]["id"] == released["lot"].pk)
    assert released_entry["files"] == 3  # the raw-data file, the certificate and its data
    assert released_entry["checks_differ"] == 0

    # Readable by its owner only: it holds the laboratory's records and people's names.
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert stat.S_IMODE((folder / "archive.json").stat().st_mode) == 0o600
    assert "[ok] completeness" in printed and "Lot SYN-OTHER-001: lots/" in printed

    report = archive_check.build_report(str(folder))
    assert report["result"] == "passed", archive_check.summary_lines(report)
    assert set(statuses(report).values()) == {"passed"}

    # The copy in the archive runs on its own, with nothing but the standard library.
    result = subprocess.run(
        [sys.executable, "-I", "verify_archive.py", "."],
        cwd=folder,
        capture_output=True,
        text=True,
        env={"PATH": os.environ.get("PATH", "")},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "The archive passed every check." in result.stdout


def test_lots_are_chosen_by_number_or_state(released, tmp_path):  # noqa: F811
    write(released, tmp_path / "one", "--lot", "SYN-OTHER-001")
    assert [p["lot"]["number"] for p in index_of(tmp_path / "one")["packages"]] == ["SYN-OTHER-001"]
    write(released, tmp_path / "released", "--state", "released")
    index = index_of(tmp_path / "released")
    assert [p["lot"]["id"] for p in index["packages"]] == [released["lot"].pk]
    assert index["selection"] == {
        **index["selection"],
        "states": ["released"],
        "lots": None,
        "lots_selected": 1,
        "lots_in_system": 2,
    }
    assert archive_check.build_report(str(tmp_path / "released"))["result"] == "passed"


@pytest.mark.parametrize(
    "extra, message",
    [
        (("--lot", "SYN-NONE-404"), "No lot is numbered SYN-NONE-404"),
        (("--state", "rejected"), "No lot matches the selection"),
    ],
)
def test_a_selection_that_finds_nothing_writes_nothing(
    released,  # noqa: F811
    tmp_path,
    extra,
    message,
):
    before = AuditEvent.objects.count()
    with pytest.raises(CommandError, match=message):
        write(released, tmp_path / "archive", *extra)
    assert not (tmp_path / "archive").exists()
    assert AuditEvent.objects.count() == before


@pytest.mark.parametrize("role", ["analyst", "reviewer", None])
def test_only_active_roles_that_read_the_audit_trail_archive(
    released,  # noqa: F811
    django_user_model,
    tmp_path,
    role,
):
    if role:
        username = person(django_user_model, f"only_{role}", role).username
        refusal = "cannot export lot records"
    else:
        auditor = released["people"]["auditor"]
        auditor.is_active = False
        auditor.save()
        username, refusal = auditor.username, "No active account"
    before = AuditEvent.objects.count()
    with pytest.raises(CommandError, match=refusal):
        call_command(
            "archive_records",
            "--output",
            str(tmp_path / "archive"),
            "--operator",
            username,
            "--purpose",
            PURPOSE,
        )
    assert not (tmp_path / "archive").exists()
    assert AuditEvent.objects.count() == before


def test_an_existing_folder_or_a_missing_purpose_is_refused(released, tmp_path):  # noqa: F811
    (tmp_path / "taken").mkdir()
    with pytest.raises(CommandError, match="already exists"):
        write(released, tmp_path / "taken")
    assert list((tmp_path / "taken").iterdir()) == []
    with pytest.raises(archive.ArchiveError, match="State why"):
        archive.write_archive(
            output=tmp_path / "new", operator=released["people"]["auditor"], purpose="  "
        )
    assert not (tmp_path / "new").exists()


def test_a_failure_part_way_leaves_an_archive_that_fails_its_check(
    released,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    export = lot_record.export_lot_record
    calls = []

    def second_fails(**kwargs):
        calls.append(kwargs["lot_pk"])
        if len(calls) == 2:
            raise RenderError("synthetic renderer failure")
        return export(**kwargs)

    monkeypatch.setattr(lot_record, "export_lot_record", second_fails)
    folder = tmp_path / "archive"
    with pytest.raises(CommandError, match=r"not finished \(synthetic renderer failure\)\. 1 of 2"):
        write(released, folder)
    assert not (folder / "archive.json").exists()
    # The first lot's export happened and stays recorded; the message says so.
    exported = AuditEvent.objects.filter(action=lot_record.EXPORT_ACTION)
    assert list(exported.values_list("object_id", flat=True)) == [str(calls[0])]
    report = archive_check.build_report(str(folder))
    assert report["result"] == "failed"
    assert statuses(report)["index"] == "failed"
    assert statuses(report)["completeness"] == "not checked"


def test_a_missing_or_added_file_fails_the_check(released, tmp_path):  # noqa: F811
    folder = tmp_path / "archive"
    write(released, folder)
    index = index_of(folder)
    (folder / index["packages"][0]["path"]).unlink()
    (folder / "lots" / "unlisted.zip").write_bytes(b"PK")
    report = archive_check.build_report(str(folder))
    assert report["result"] == "failed"
    assert statuses(report)["checksums"] == statuses(report)["completeness"] == "failed"
    assert any("missing" in p for p in problems(report, "completeness"))
    assert any("lots/unlisted.zip" in p for p in problems(report, "completeness"))
    assert any("not in SHA256SUMS" in p for p in problems(report, "checksums"))


def repack(path, change):
    """Rewrite a package with ``change(members)`` applied, keeping its member order."""
    with zipfile.ZipFile(path) as packed:
        members = [(i.filename, packed.read(i.filename)) for i in packed.infolist()]
    members = change(members)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as packed:
        for name, data in members:
            packed.writestr(name, data)


def reindex(folder, index):
    for package in index["packages"]:
        data = (folder / package["path"]).read_bytes()
        package["size"], package["sha256"] = len(data), hashlib.sha256(data).hexdigest()
    (folder / "archive.json").write_bytes(archive_check.report_bytes(index))
    reseal(folder)


def test_a_package_altered_inside_fails_even_with_new_outer_checksums(
    released,  # noqa: F811
    tmp_path,
):
    folder = tmp_path / "archive"
    write(released, folder)
    index = index_of(folder)
    path = folder / index["packages"][0]["path"]

    def alter(members):
        return [
            (n, d.replace(b"Synthetic", b"Edited", 1) if n.endswith("/record.json") else d)
            for n, d in members
        ]

    repack(path, alter)
    reindex(folder, index)
    report = archive_check.build_report(str(folder))
    assert statuses(report)["checksums"] == statuses(report)["completeness"] == "passed"
    assert statuses(report)["packages"] == "failed"
    assert any("record.json does not match its SHA-256" in p for p in problems(report, "packages"))


def test_a_package_of_another_lot_or_export_fails_the_check(released, tmp_path):  # noqa: F811
    folder = tmp_path / "archive"
    write(released, folder)
    index = index_of(folder)
    first, second = index["packages"]
    first["export_id"], second["export_id"] = second["export_id"], first["export_id"]
    first["lot"], second["lot"] = second["lot"], first["lot"]
    reindex(folder, index)
    found = problems(archive_check.build_report(str(folder)), "packages")
    assert any("not the export the index names" in p for p in found)
    assert any("the record of another lot" in p for p in found)


def test_evidence_that_differed_when_archived_is_reported(
    released,  # noqa: F811
    tmp_path,
):
    alter_raw_file(released["raw"])
    folder = tmp_path / "archive"
    output = io.StringIO()
    # The archive is complete, and it says the evidence it holds was already damaged.
    with pytest.raises(CommandError, match="findings marked REVIEW") as refused:
        write(released, folder, "--lot", released["lot"].number, stdout=output)
    assert refused.value.returncode == 2
    assert "1 stored checksums or hashes differ" in output.getvalue()
    report = archive_check.build_report(str(folder))
    assert statuses(report)["packages"] == "passed"
    assert statuses(report)["evidence"] == "review"
    assert report["result"] == "review"
    assert any("analytical.rawdatafile" in p for p in problems(report, "evidence"))
    result = subprocess.run(
        [sys.executable, "-I", "verify_archive.py", "."], cwd=folder, capture_output=True
    )
    assert result.returncode == 2


def test_the_report_is_kept_and_never_overwritten(released, tmp_path):  # noqa: F811
    folder = tmp_path / "archive"
    write(released, folder, "--lot", released["lot"].number)
    report = tmp_path / "check.json"
    with pytest.raises(CommandError, match="outside the archive"):
        call_command("verify_archive", str(folder), "--report", str(folder / "check.json"))
    output = io.StringIO()
    call_command("verify_archive", str(folder), "--report", str(report), stdout=output)
    kept = json.loads(report.read_text())
    assert kept["format"] == "oq.archive-check/1"
    assert kept["result"] == "passed"
    assert kept["archive_id"] == index_of(folder)["archive"]["id"]
    assert stat.S_IMODE(report.stat().st_mode) == 0o600
    with pytest.raises(CommandError, match="already exists"):
        call_command("verify_archive", str(folder), "--report", str(report))
    assert json.loads(report.read_text()) == kept


def test_the_check_reads_no_database(released, tmp_path, django_assert_num_queries):  # noqa: F811
    folder = tmp_path / "archive"
    write(released, folder, "--lot", released["lot"].number)
    with django_assert_num_queries(0):
        call_command("verify_archive", str(folder), stdout=io.StringIO())
    with pytest.raises(CommandError, match="check failed"):
        call_command("verify_archive", str(tmp_path / "nothing"), stdout=io.StringIO())


def test_a_later_archive_keeps_everything_the_earlier_one_held(released, tmp_path):  # noqa: F811
    earlier, later, partial = tmp_path / "earlier", tmp_path / "later", tmp_path / "partial"
    write(released, earlier)
    write(released, later)
    report = archive_check.build_report(str(later), str(earlier))
    # The later archive holds more (the earlier export's audit events) and nothing less.
    assert report["result"] == "passed", archive_check.summary_lines(report)
    assert statuses(report)["retained"] == statuses(report)["changed values"] == "passed"
    assert report["earlier"]["archive_id"] == index_of(earlier)["archive"]["id"]

    write(released, partial, "--lot", released["lot"].number)
    report = archive_check.build_report(str(partial), str(earlier))
    assert report["result"] == "failed"
    assert problems(report, "retained") == ["lot SYN-OTHER-001 is not in the later archive"]


def record_with(**parts):
    record = {
        "sections": [
            {
                "type": "quality.lot",
                "part": "lot",
                "records": [{"id": 1, "fields": {"state": "released", "revision": 4}}],
            },
            {
                "type": "analytical.analyticaltest",
                "part": "lot",
                "records": [{"id": 7, "fields": {"value": "1.2345"}}],
            },
            {
                "type": "catalog.specificationversion",
                "part": "referenced",
                "records": [{"id": 5, "fields": {"title": "Assay"}}],
            },
        ],
        "signatures": [
            {
                "id": 3,
                "fields": {
                    "object_type": "analytical.analyticaltest",
                    "object_id": "7",
                    "content_hash": "a",
                },
            },
            {
                "id": 4,
                "fields": {
                    "object_type": "catalog.specificationversion",
                    "object_id": "5",
                    "content_hash": "c",
                },
            },
        ],
        "audit_trail": [{"id": "e1", "fields": {"action": "lot.received"}}],
        "files": [
            {
                "path": "files/raw-data/test-7/1-a.txt",
                "record": "analytical.rawdatafile:1",
                "sha256": "f" * 64,
            }
        ],
    }
    record.update(parts)
    return {'"1"': ({"lot": {"number": "SYN-1"}}, record)}


def test_the_comparison_names_what_was_lost_or_changed():
    before = record_with()
    assert {c["check"]: c["status"] for c in archive_check.compare(before, before)} == {
        "retained": "passed",
        "changed values": "passed",
    }
    after = record_with(
        sections=[
            {
                "type": "quality.lot",
                "part": "lot",
                "records": [{"id": 1, "fields": {"state": "rejected", "revision": 4.0}}],
            },
            {
                "type": "analytical.analyticaltest",
                "part": "lot",
                "records": [{"id": 7, "fields": {}}],
            },
        ],
        signatures=[
            {
                "id": 3,
                "fields": {
                    "object_type": "analytical.analyticaltest",
                    "object_id": "7",
                    "content_hash": "b",
                },
            }
        ],
        audit_trail=[],
        files=[
            {
                "path": "files/raw-data/test-7/1-renamed.txt",
                "record": "analytical.rawdatafile:1",
                "sha256": "0" * 64,
            }
        ],
    )
    retained, changed = archive_check.compare(before, after)
    assert retained["status"] == "failed"
    assert retained["problems"] == [
        "lot SYN-1: analytical.analyticaltest 7 no longer holds value",
        "lot SYN-1: signature 3 differs",
        "lot SYN-1: audit event e1 is no longer in the record",
        "lot SYN-1: file files/raw-data/test-7/1-a.txt of analytical.rawdatafile:1 is missing "
        "or differs",
    ]
    # Values of a lot's records change as work continues, and configuration is read as it
    # stands at each export: listed for review, not failed. 4 and 4.0 are not the same value.
    assert changed["status"] == "review"
    assert changed["problems"] == [
        "lot SYN-1: catalog.specificationversion 5 is no longer in the record",
        "lot SYN-1: quality.lot 1 revision changed",
        "lot SYN-1: quality.lot 1 state changed",
        "lot SYN-1: signature 4 is no longer in the record",
    ]
    # A file found under another name with the same bytes is the same file.
    moved = record_with(
        files=[
            {
                "path": "files/raw-data/test-7/1-renamed.txt",
                "record": "analytical.rawdatafile:1",
                "sha256": "f" * 64,
            }
        ]
    )
    assert archive_check.compare(before, moved)[0]["status"] == "passed"
    assert archive_check.compare(before, {})[0]["problems"] == [
        "lot SYN-1 is not in the later archive"
    ]
    assert archive_check.compare(before, {}, later_listed=["1"])[0]["problems"] == [
        "lot SYN-1: its package in the later archive cannot be read"
    ]


def test_an_altered_index_or_links_fail_without_stopping_the_check(
    released,  # noqa: F811
    tmp_path,
):
    folder = tmp_path / "archive"
    write(released, folder, "--lot", released["lot"].number)
    index = index_of(folder)
    package = index["packages"][0]["path"]

    # A package replaced by a link to a copy elsewhere: the archive no longer holds its bytes.
    outside = tmp_path / "elsewhere.zip"
    (folder / package).rename(outside)
    (folder / package).symlink_to(outside)
    report = archive_check.build_report(str(folder))
    assert report["result"] == "failed"
    assert any("not a regular file" in p for p in problems(report, "checksums"))
    assert any("is missing" in p for p in problems(report, "completeness"))
    (folder / package).unlink()
    outside.rename(folder / package)
    assert archive_check.build_report(str(folder))["result"] == "passed"

    # Malformed index values are findings, never a crash.
    for change in (
        {"archive": None, "packages": {"not": "a list"}},
        {"packages": [{"path": "lots/x.zip", "lot": {"id": [1], "number": None}}]},
        {"packages": [], "selection": {"lots_selected": 0}},
    ):
        broken = tmp_path / f"broken-{len(change)}-{len(str(change))}"
        shutil.copytree(folder, broken)
        (broken / "archive.json").write_bytes(archive_check.report_bytes({**index, **change}))
        reseal(broken)
        report = archive_check.build_report(str(broken))
        assert report["result"] == "failed", change


def test_a_package_holding_a_member_twice_fails(released, tmp_path):  # noqa: F811
    folder = tmp_path / "archive"
    write(released, folder, "--lot", released["lot"].number)
    index = index_of(folder)
    path = folder / index["packages"][0]["path"]

    def twice(members):
        record = next((n, d) for n, d in members if n.endswith("/record.json"))
        altered = (record[0], record[1].replace(b'"released"', b'"rejected"', 1))
        return [altered, *members]

    with pytest.warns(UserWarning, match="Duplicate name"):
        repack(path, twice)
    reindex(folder, index)
    report = archive_check.build_report(str(folder))
    assert problems(report, "packages") == [
        f"{index['packages'][0]['path']} holds two members of the same name"
    ]


@pytest.mark.parametrize(
    "name, document",
    [
        ("record.pdf", True),
        ("record.json", True),
        ("files/certificates/CoA-1-v1.pdf", True),
        ("files/certificates/CoA-1-v1-data.json", True),
        # Raw data is kept as uploaded, whatever its name: checked by hash only.
        ("files/raw-data/test-7/1-scan.pdf", False),
        ("files/raw-data/test-7/2-result.json", False),
    ],
)
def test_only_the_copies_and_certificates_are_read_as_documents(name, document):
    assert archive_check.is_document(name) is document


HEAD = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n"


@pytest.mark.parametrize(
    "data, problem",
    [
        (HEAD + b"xref\n0 1\ntrailer\nstartxref\n%d\n%%%%EOF\n" % len(HEAD), None),
        (HEAD + b"startxref\n9\n%%EOF", None),
        (b"<html>not a pdf</html>", "does not start with a PDF header"),
        (b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n", "has no cross-reference position"),
        (b"%PDF-1.7\nstartxref\n9999\n%%EOF\n", "beyond its end"),
        (b"%PDF-1.7\n garbage \nstartxref\n10\n%%EOF\n", "holds no cross-reference"),
    ],
)
def test_a_pdf_needs_the_structure_a_reader_uses(data, problem):
    found = archive_check.pdf_problem(data)
    assert found is None if problem is None else problem in found


@pytest.mark.parametrize(
    "name, inside",
    [
        ("lots/1-a.zip", True),
        ("../a", False),
        ("/etc/passwd", False),
        ("a//b", False),
        ("C:/a", False),
        ("a\\b", False),
        ("", False),
    ],
)
def test_names_in_an_archive_stay_inside_it(name, inside):
    assert archive_check.inside(name) is inside


def test_the_check_runs_without_the_application():
    """It is copied into archives that outlive the system: standard library and Python 3.10."""
    source = open(archive_check.__file__, encoding="utf-8").read()
    tree = ast.parse(source, feature_version=(3, 10))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            imported.add(node.module.split(".")[0])
    assert imported <= set(sys.stdlib_module_names)


def test_a_damaged_compressed_member_fails_without_stopping_the_check(
    released,  # noqa: F811
    tmp_path,
):
    folder = tmp_path / "archive"
    write(released, folder)
    index = index_of(folder)
    path = folder / index["packages"][0]["path"]
    with zipfile.ZipFile(path) as packed:
        info = next(i for i in packed.infolist() if i.filename.endswith("/record.json"))
    assert info.compress_type == zipfile.ZIP_DEFLATED
    data = bytearray(path.read_bytes())
    start = info.header_offset + 30 + len(info.filename.encode()) + len(info.extra)
    for offset in range(start + 2, start + info.compress_size - 2, 7):
        data[offset] ^= 0xFF
    path.write_bytes(bytes(data))
    reindex(folder, index)
    report = archive_check.build_report(str(folder))
    assert statuses(report)["completeness"] == "passed"
    assert statuses(report)["packages"] == "failed"
    assert any("record.json" in p or "cannot be read" in p for p in problems(report, "packages"))
    assert statuses(report)["readable"] == statuses(report)["evidence"] == "failed"
    assert problems(report, "evidence") == [
        "1 of 2 packages could not be read (see completeness and packages)"
    ]
