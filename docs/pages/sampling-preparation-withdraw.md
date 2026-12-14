---
title: Withdraw preparation
urls: sampling:preparation_withdraw
views: sampling.preparation_views.change_preparation
templates: catalog/form.html
models: sampling.SamplePreparation, sampling.SampleAliquot, quality.Lot, quality.Sample, core.AuditEvent
reviewed: 2026-12-14
summary: Withdraw a preparation entered in error. The details and your reason stay on file. The sample or aliquot and the amount left remain unchanged.
---

## Common tasks
### Withdraw an entry recorded in error
1. Check [[Preparation]], [[Lot]], [[Source]], [[Prepared by]] and the work described.
2. Explain the error in [[Reason]] and select [[Withdraw preparation]].
### Fix a detail instead
1. Select [[Cancel]] to return to the preparation.
2. Use [[Correct preparation]] if the time, procedure or description needs a correction.

## Good to know
- Withdrawal ends this chain of entries. The earlier records remain available.
- If the wrong source or preparer was recorded, the person who did the work can add a fresh preparation on the right source while it is available.
- Withdrawing a preparation leaves the aliquot in place. Withdrawing the aliquot itself is a separate action with its own checks.
- Recording a withdrawal makes you a lot author. You cannot decide this lot.

## Purpose

Keep a reasoned history when an entry should never have been recorded, for example a duplicate.

## Who can use it

Sign in as an analyst. Other roles alone receive 403, including admin. A missing record returns 404. An entry already corrected or withdrawn, or a lot outside quarantine, sends you back to the preparation with the reason.

## Layout

The preparation, lot, source, preparer and details of the work appear above the reason. With JavaScript the form opens in a small dialog.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Withdraw preparation** | Form open | Analyst | Saves the withdrawal and opens the linked entry with confirmation. Invalid entries stay on the form with errors (422) |
| **Cancel** | Form open | Analyst | Returns to the preparation without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Preparation, Lot, Source | `SamplePreparation.corrects`, `Sample.lot`, `SamplePreparation.sample`, `.aliquot` | Identifiers | — | Entry being withdrawn and its source sample or aliquot |
| Prepared by, Prepared | `SamplePreparation.prepared_by`, `.prepared_at` | User, time | — | Original preparer and time |
| Procedure reference, Procedure version, Work performed | `SamplePreparation.procedure`, `.procedure_version`, `.work` | Text | — | Details preserved with the withdrawal |
| Reason | `SamplePreparation.reason`, `AuditEvent.reason` | Text, max 2000 | Yes | Why the entry should be withdrawn |
| expected_revision (hidden) | `Lot.revision` | Integer | Yes | Lot revision seen when the form opened |

## Rules and hidden logic

- Only the latest current entry can be withdrawn, even after the material has been used up. The lot must still be in quarantine.
- Saving checks the lot revision and current entry again under lock. If the lot changed, reload and review it first.
- The new entry keeps the source, preparer and details. The earlier entry becomes Superseded. The new one shows Withdrawn and cannot itself be changed.
- The withdrawal, a one-step increase in lot revision and the `sample.preparation_withdrawn` event save together. No signature or PIN is requested. All recorders remain excluded from the lot decision.

## Related pages

- Sample preparation, Correct preparation, Record preparation
- Sample record, Aliquot record
