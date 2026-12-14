---
title: Worksheet
urls: worksheets:detail
views: worksheets.views.detail
templates: worksheets/detail.html, ops/record.html
models: worksheets.Worksheet, worksheets.Entry, worksheets.Checklist, quality.Sample, catalog.MethodRevision, laboratory.Qualification, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-14
summary: Read the worksheet, including any deviations, earlier entries and corrections. The analyst submits the work and another person reviews or returns it.
---

## Common tasks

### Continue your worksheet

1. Check the [[Format]], [[Lot sample]] if shown and [[Next step]] for guided work.
2. Select [[Record next step]] or [[Record entry]].
3. After recording the work, check the entries and select [[Submit worksheet]].

### Respond to a return

1. Read the reason beside [[Returned]].
2. Select [[Correct entry]] under a current entry and explain the change.
3. Check the full record and select [[Submit worksheet]] again.

### Review another person's work

1. Start with [[Deviations and corrections]]. Select a label to see that entry.
2. Read all [[Entries]], including earlier versions. Check any equipment, stock and qualification references.
3. Select [[Review worksheet]] to sign the review or [[Return worksheet]] to request a correction.

### Close unfinished work

1. On your open or returned worksheet choose [[More]], then [[Cancel worksheet]].
2. State why you are stopping and sign. The recorded work stays visible.

## Good to know

- Corrections leave the original text, author, time and resource use on record. Earlier entries are marked.
- If the checklist or method goes out of force, open work takes no more entries. The analyst can sign a cancellation. A submitted worksheet can still be reviewed.
- Notes and signatures support the record. They do not satisfy a testing requirement, use sample material or change a signed lot decision.

## Purpose

Follow one worksheet from opening to a signed review or cancellation.

## Who can use it

Sign in as an analyst, reviewer, quality person, auditor or administrator. A signed-in account without a laboratory role receives 403. Only the analyst who opened the worksheet may record, correct, submit or cancel it. A different reviewer handles a submission. Other roles do not see those controls.

## Layout

The title, WS-number, status, revision and actions come first. A returned or cancelled record shows the reason. **Details** gives the analyst, format, any checklist and lot sample, and the next guided step when available. **Deviations and corrections** appears before the full chronological **Entries**. A new worksheet shows “No entries recorded yet.” **Signatures** and audit history follow.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Checklist, Lot sample, qualification | When recorded | Reader | Opens the checklist, lot or qualification |
| Deviation or correction label | When present | Reader | Jumps to the entry |
| Record next step, Record entry | Open or returned, permission to continue | Original analyst | Opens the next guided step or a free note |
| Correct entry | Current entry on editable work | Original analyst | Opens a correction with the current wording |
| Submit worksheet | Ready for review, with a change since any return | Original analyst | Opens the submission signature |
| More, Cancel worksheet | Open or returned | Original analyst | Opens the cancellation signature |
| Review worksheet, Return worksheet | Awaiting review and independent | Eligible reviewer | Opens the selected signing form |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Title, number, revision, status | `Worksheet.title`, `pk`, `revision`, `state` | Text and numbers | — | Worksheet identity and current stage |
| Format, Analyst, Opened | `checklist`, `created_by`, `created_at` | Text, person, server time | — | Guided or Free-form, owner and opening |
| Checklist, Document, Next step | `Checklist.method`, `MethodRevision.document_ref`, `Checklist.steps` | Link and text | — | Fixed method and checklist versions, step due |
| Lot sample | `Worksheet.sample` | Link | — | Sample reference and lot number |
| Entries | `Entry.number`, `worksheet_revision`, `note`, `recorded_at`, `recorded_by` | Number, text, time and person | — | Each entry as recorded and any later version |
| Deviation, Reason for deviation, Reason for correction | `deviation`, `deviation_reason`, `correction_reason` | Text | — | What departed from the expected work and why, or why text changed |
| Analyst qualification, Equipment, Reagents and standards | `eligibility` | References | — | Evidence of the original guided step |
| Reviewer qualification | `Worksheet.review_evidence` | Link | — | Qualification used when the method requires one |
| Signatures and history | `ElectronicSignature`, `AuditEvent` | Records | — | Signers, meanings, times, revisions, hashes, changes and reasons |

## Rules and hidden logic

- Guided work requires all steps in order and an active checklist and method. Free-form work needs at least one entry for submission.
- Submitted work takes no edits until returned. Review and return need an independent reviewer and the qualification the original method version requires. A returned worksheet needs a new entry or correction before resubmission.
- Reviewed and cancelled records are final. Opening a worksheet signs nothing. A worksheet with a lot sample travels with that lot's complete record.

## Related pages

- [Worksheets](/worksheets/)
- [Checklists](/worksheets/checklists/)
- [Material lots](/lots/)
