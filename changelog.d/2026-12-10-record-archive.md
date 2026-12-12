---
date: 2026-12-10
type: added
impact: high
title: Archive the records of lots in one folder and check the archive without the system
area: Deployment
pr: 133
---
An operator can archive the records of every lot, or of chosen lots, in one folder: each lot's record as **Export record** builds it, an index and a checksum for every file. The archive carries its own check, which needs only Python and no database, so it can be checked for as long as the records are kept and after the system is retired. Given an earlier archive, for example one taken before an upgrade, the check also confirms that every record, signature, audit event and file the earlier archive held is still there unchanged.

## Technical notes
- New commands `archive_records --output DIR --operator USERNAME --purpose TEXT [--lot NUMBER] [--state STATE]` and `verify_archive DIR [--earlier DIR] [--report FILE]`; the procedure is in `docs/operations.md` (Archive of lot records).
- The archive holds `lots/*.zip` (each an `oq.lot-record/1` package), `archive.json` (schema `oq.record-archive/1`), `README.txt`, `SHA256SUMS` and `verify_archive.py` (Python standard library only, 3.10 or later). The check report is `oq.archive-check/1`. Exit status: 0 passed, 2 nothing failed but findings need review, 1 failed.
- Each lot's export is recorded in its audit trail as `lot.record_exported`, as a download from the lot page is. No migration.
