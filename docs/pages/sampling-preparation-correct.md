---
title: Correct preparation
urls: sampling:preparation_correct
views: sampling.preparation_views.change_preparation
templates: catalog/form.html
models: sampling.SamplePreparation, sampling.SampleAliquot, sampling.SampleReceipt, quality.Sample, quality.Lot, core.AuditEvent
reviewed: 2026-12-14
summary: Add a linked correction to a preparation while the lot is in quarantine. The earlier entry stays on file with the original preparer and the source.
---

## Common tasks
### Correct the details
1. Check [[Preparation]], [[Source]] and [[Prepared by]].
2. Update [[Prepared at]], [[Procedure reference]], [[Procedure version]] or [[Work performed]].
3. Explain the change in [[Reason]] and select [[Correct preparation]].
### Deal with a wrong source or preparer
1. Select [[Cancel]] to return to the preparation.
2. Use [[More]] then [[Withdraw preparation]] on that record. The person who did the work can record it against the right source.

## Good to know
- Only the current entry can be corrected. Follow its links to find the latest record if someone already changed it.
- A reason alone cannot correct a preparation. Change at least one detail.
- The correction names you as its recorder and keeps the original preparer. Both count as lot authors.
- You can correct the record after the material is used up while the lot stays in quarantine.

## Purpose

Correct the recorded time, procedure or description without losing the earlier account of the work.

## Who can use it

Sign in as an analyst. Other roles alone receive 403, including admin. A missing record returns 404. A superseded or withdrawn entry or a lot outside quarantine returns you to the preparation with the reason.

## Layout

The page identifies the entry, lot, source and preparer. The form opens in a medium dialog with JavaScript. It starts with the current details and a blank reason.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Correct preparation** | Form open | Analyst | Saves a linked entry and opens it with confirmation. Invalid entries stay on the form with errors (422) |
| **Cancel** | Form open | Analyst | Returns to the preparation without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Preparation, Lot, Source, Prepared by | `SamplePreparation.corrects`, `Sample.lot`, `SamplePreparation.sample`, `.aliquot`, `.prepared_by` | Identifiers, user | — | The entry being corrected, source sample or aliquot, and original preparer |
| Prepared at | `SamplePreparation.prepared_at` | Local date and time | Yes | When the work took place |
| Procedure reference | `SamplePreparation.procedure` | Text, max 160 | Yes | Identifier of the procedure used |
| Procedure version | `SamplePreparation.procedure_version` | Text, max 60 | Yes | Version used |
| Work performed | `SamplePreparation.work` | Text, max 2000 | Yes | Description of the work |
| Reason | `SamplePreparation.reason`, `AuditEvent.reason` | Text, max 2000 | Yes | Why the earlier record needed correction |
| expected_revision (hidden) | `Lot.revision` | Integer | Yes | Lot revision seen when the form opened |

## Rules and hidden logic

- Change at least one preparation detail or the form says "Change a preparation detail or cancel." A correction keeps the source and preparer.
- The preparation cannot be in the future, after the original record was made, or before the minute of receipt, quality acceptance or aliquoting, whichever applies last.
- Saving checks the lot revision and current entry again under lock. If the lot changed, reload and review before trying again.
- The new entry supersedes the earlier one, increases the lot revision by one and records `sample.preparation_corrected` with the previous and new details together. No PIN or signature is requested. Everyone who records a version is excluded from the lot decision.

## Related pages

- Sample preparation, Withdraw preparation
- Sample record, Aliquot record
