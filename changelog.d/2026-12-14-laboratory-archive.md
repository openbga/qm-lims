---
date: 2026-12-14
type: added
impact: high
title: Archive equipment, training, monitoring and validation records independently of lots
area: Deployment
pr: 197
---
An operator can keep a readable copy of these records with their audit trails, signatures and original rehearsal files, even if the laboratory has no lots. Operators can also include every equipment use, including work outside lots. A check runs with Python alone and can compare records from before and after an upgrade.

## Technical notes
- Run `archive_records --laboratory` with an operator, purpose and new output folder. The index uses `oq.laboratory-archive/1`. The existing lot archive format and default selection stay the same.
- Add `--equipment-uses` to `--laboratory` for `oq.laboratory-archive/2`. It keeps work references but omits reagent use rows. Compare archives made with the same selection.
- The operator's audit event `laboratory.records_archived` records the purpose, counts, archive id and index SHA-256. Keep the digest separately. See [Archive of laboratory records](https://github.com/openbga/qm-lims/blob/develop/docs/operations.md#archive-of-laboratory-records).
- The check requires the signature of each concluded periodic review and compares the signed revision and evidence checksum with the archived review. It also checks every other signed field, including the outcome and summary.
- Use `verify_archive` or the copy in the archive. Write the report outside both folders when comparing archives. No migration.
