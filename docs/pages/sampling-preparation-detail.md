---
title: Sample preparation
urls: sampling:preparation_detail
views: sampling.preparation_views.preparation_detail
templates: ops/record.html
models: sampling.SamplePreparation, sampling.SampleAliquot, quality.Sample, quality.Lot, core.AuditEvent
reviewed: 2026-12-14
summary: Check which material was prepared, who did the work and which procedure they used. Follow corrections and withdrawals to see exactly what changed and who recorded each change.
---

## Common tasks
### Check the source and the work
1. Open [[Sample]] or [[Aliquot]] to check which material the entry describes.
2. Compare [[Prepared]] with [[Recorded]] to distinguish who did the work from who wrote this entry.
### Follow a correction
1. Follow [[Corrects]] or [[Withdraws]] to read the previous entry.
2. Follow [[Corrected by]] or [[Withdrawn by]] to reach the next entry. Repeat until you reach [[Current]] or [[Withdrawn]].
### Fix a mistake
1. On a [[Current]] record choose [[Correct preparation]] to fix the details.
2. If the source or preparer is wrong, choose [[More]] and then [[Withdraw preparation]].

## Good to know
- An analyst can correct or withdraw a current record while the lot is in quarantine. The earlier entry stays available.
- [[Superseded]] means another entry follows this one. [[Withdrawn]] ends that chain.
- An aliquot with a current preparation cannot be withdrawn as recorded in error.
- Only aliquots and test use change the quantity left. A preparation records the work.

## Purpose

Review one preparation entry, its origin and any subsequent change. The sample lists the whole history for itself and its aliquots.

## Who can use it

Sign in with the analyst, reviewer, quality, admin or auditor role. Other accounts receive 403 and missing records return 404. Only analysts see or can use the correction and withdrawal forms.

## Layout

The header shows the preparation identifier, status and any available actions. Details show the source, work, who prepared it, who recorded this entry, the reason and any adjacent entries. The shared Signatures panel is empty because preparations require no signature. History shows this entry's audit event.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Lot**, **Sample**, **Aliquot** | Aliquot only for work on one | All readers | Opens the lot's sampling page or the source record |
| **Corrects**, **Withdraws** | A previous entry exists | All readers | Opens that entry |
| **Corrected by**, **Withdrawn by** | Another entry follows | All readers | Opens the next entry |
| **Correct preparation** | Current entry on a quarantined lot | Analyst | Opens the correction form |
| **Withdraw preparation** under **More** | Current entry on a quarantined lot | Analyst | Opens the withdrawal form |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Identifier, status | `SamplePreparation.id`, `.withdrawn`, `.corrected_by` | PREP number, state | — | Identifies this entry and its place in the chain |
| Lot, Sample, Aliquot | `Sample.lot`, `SamplePreparation.sample`, `.aliquot` | Links | — | Lot and source of the work |
| Prepared | `SamplePreparation.prepared_at`, `.prepared_by` | Time, user | — | When the work happened and who did it |
| Procedure reference, Procedure version | `SamplePreparation.procedure`, `.procedure_version` | Text | — | Document and version used |
| Work performed | `SamplePreparation.work` | Text | — | Description of the work |
| Recorded, Reason | `SamplePreparation.recorded_at`, `.recorded_by`, `.reason` | Time, user, text | — | When, by whom and why this entry was made |
| Corrects, Withdraws, Corrected by, Withdrawn by | `SamplePreparation.corrects`, `.corrected_by` | Links | — | Previous or following entry, where present |

## Rules and hidden logic

- A withdrawal shows Withdrawn. An entry followed by a correction or withdrawal shows Superseded. Other entries show Current.
- An analyst can still correct or withdraw a current entry after the material is used up while the lot remains in quarantine. Once the lot leaves quarantine, all preparation records are read-only.
- Opening this page writes no event or signature. Each linked entry has its own audit history. The lot record export includes all of them.

## Related pages

- [Samples](/sampling/samples/)
- Lot requirements and sampling, Sample record, Aliquot record
- Record preparation, Correct preparation, Withdraw preparation
