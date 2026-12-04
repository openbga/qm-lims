---
date: 2026-12-04
type: added
impact: high
title: Record storage excursions and review what was held at the location during them
area: Stability
link: stability:excursion_list
pr: 115
---
Under **Stability › Excursions**, anyone in the laboratory records a time a refrigerator, freezer, room or stability chamber was outside the condition it keeps: when it began and ended, what went outside and the most extreme reading, and the alarm or report of the monitoring system. The record lists the lot samples and reserve samples held there during it and, for a stability chamber, the studies and pulls stored in it. While it awaits review, the QC disposition of a lot whose sample it held and the acceptance of a pull it affected are refused. A quality person who recorded neither the excursion nor its end signs **Conclude**: no effect on what was stored, or the effect assessed in an impact assessment started from the excursion with **Assess impact**. An excursion recorded in error is withdrawn with a signature.

## Technical notes
- Migration `stability.0009_storage_excursion` adds the `StorageExcursion` table with a database guard: what was recorded is fixed, the end is recorded once, a concluded or withdrawn excursion never changes and none is deleted.
- Migration `impact.0004_storage_excursion_cause` adds the cause `storage_excursion` and the column `excursion` to impact assessments.
- New audit actions: `excursion.recorded` and `excursion.ended`. The conclusion is signed with the meaning `excursion_reviewed` and the withdrawal with `withdrawn` on `stability.storageexcursion`; the conclusion freezes the records found under the schema `stability.storage-excursion/1`.
- Records held are found from the custody records: a lot sample from its receipt, moves and disposal (a sample rejected on receipt is left out), a reserve sample from where it was placed, its moves and disposal, and the stability studies from the pulls recorded in the location's chamber.
