"""The laboratory archive keeps cleaning verification plans and verifications with their signed
conclusions, and its standalone check finds a concluded verification changed after signing
(synthetic data only)."""

import pytest

from cleaning import services
from reporting import archive_check as check
from tests.test_equipment_use_archive import replace_rows
from tests.test_laboratory_archive import rows, standalone, write
from tests.test_record_archive import index_of, statuses

from .conftest import MET, by_key, conclude, log_all, result, review, start, visual

pytestmark = pytest.mark.django_db(transaction=True)


def test_the_laboratory_archive_keeps_cleaning_verifications(people, plan, tmp_path):
    # A draft's lines are left out: they may still be removed.
    draft = services.draft_version(actor=people["author"], plan=plan, reason="Synthetic draft")
    verification = start(people, plan)
    log_all(people, verification)
    for (where, _), test in by_key(verification).items():
        result(people, test, "100" if where == "rinse" else "1.0")
        review(people, test)
    visual(people, verification)
    conclude(people, verification, MET)
    folder = tmp_path / "laboratory"
    write(folder, people["auditor"])
    index = index_of(folder)
    assert index["schema"] == check.LAB_SCHEMA == "oq.laboratory-archive/5"
    tables = [table["type"] for table in index["tables"]]
    assert set(check.CLEANING_RECORDS) <= set(tables)
    (saved,) = rows(folder, "cleaning.verification")
    assert saved["outcome"] == "met" and saved["content"]["outcome"] == "met"
    assert len(rows(folder, "cleaning.sample")) == 3
    assert {row["version"] for row in rows(folder, "cleaning.location")} == {
        services.in_force(plan).pk
    }
    assert draft.locations.count() == 3
    assert "cleaning" in (folder / "README.txt").read_text()
    assert standalone(folder).returncode == 0

    # A concluded verification changed after its signature no longer matches its evidence.
    replace_rows(
        folder, "cleaning.verification", [saved | {"content": {**saved["content"], "outcome": "x"}}]
    )
    assert statuses(check.build_report(folder))["evidence"] != "passed"
