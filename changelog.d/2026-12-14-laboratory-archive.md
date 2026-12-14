---
date: 2026-12-14
type: added
impact: high
title: Archive equipment, training, monitoring and validation records independently of lots
area: Deployment
---
An operator can keep a readable copy of these records with their audit trails, signatures and original rehearsal files, even if the laboratory has no lots. The archive includes a check that runs with Python alone and can compare records from before and after an upgrade.

## Technical notes
- Run `archive_records --laboratory` with an operator, purpose and new output folder. The index uses `oq.laboratory-archive/1`. The existing lot archive format and default selection stay the same.
- The operator's audit event `laboratory.records_archived` records the purpose, counts, archive id and index SHA-256. Keep the digest separately. See [Archive of laboratory records](https://github.com/openbga/qm-lims/blob/develop/docs/operations.md#archive-of-laboratory-records).
- Use `verify_archive` or the copy in the archive. Write the report outside both folders when comparing archives. No migration.
