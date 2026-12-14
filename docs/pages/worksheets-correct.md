---
title: Correct entry
urls: worksheets:correct
views: worksheets.views.entry
templates: catalog/form.html
models: analytical.AnalyticalTest, analytical.QCBatch, worksheets.Worksheet, worksheets.Entry, worksheets.Checklist, laboratory.Qualification, core.AuditEvent
reviewed: 2026-12-14
summary: Correct the current wording of a worksheet entry. State why. The earlier entry, qualification and resources remain on record.
---

## Common tasks

### Correct an entry

1. Check the [[Worksheet]] and [[Entry]] and, on guided work, the [[Step]].
2. Edit the [[Note]]. Give a [[Reason for correction]].
3. Select [[Correct entry]].

### Clarify a departure

1. Check the existing [[Deviation]] and [[Reason for deviation]].
2. Update both as needed and explain the change under [[Reason for correction]].
3. Select [[Correct entry]].

## Good to know

- Check [[Linked test]] and [[Batch QC]] if shown. Correcting a step keeps any earlier reason it was limited to preparation.
- A correction keeps the step, sample, method and resource evidence. It records no new resource use.
- Only the current version can be corrected. Earlier wording and reasons stay visible.
- Giving a new reason alone does not change the entry. Change the note, the deviation or its explanation.

## Purpose

Keep an attributed, reasoned correction beside the original record.

## Who can use it

Sign in as the analyst who opened the worksheet. Other roles receive 403. Ineligible analysts and stale links return to the worksheet with a message.

## Layout

Check the worksheet revision and entry number above the current wording. The reason for correction starts blank. There are no resource selectors.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Correct entry | Current entry on open or returned work | Original analyst | Adds the correction and returns to the worksheet |
| Cancel | Always | Original analyst | Leaves the entry unchanged |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Worksheet, Revision, Entry | `Worksheet.pk`, `revision`, `Entry.number` | Text and integers | — | Record and original entry number |
| Checklist, Step, Lot sample | `Worksheet.checklist`, `Checklist.steps`, `Worksheet.sample` | Text | — | Original context when present |
| Linked test, Batch QC, Preparation only | `Worksheet.test`, `AnalyticalTest.batch` | References and text | — | Test number, code and revision, batch status and any reason work is limited to preparation |
| Evidence check (hidden) | — | Text | When linked | Identifies the evidence shown. Reload and check any changes before saving |
| Note | `Entry.note` | Text up to 4,000 characters | Yes | Correct wording |
| Deviation, Reason for deviation | `deviation`, `deviation_reason` | Text up to 1,000 characters each | Together | Keep both or leave both empty |
| Reason for correction | `correction_reason` | Text up to 2,000 characters | Yes | Explain the change |
| Expected revision and number (hidden) | `Worksheet.revision`, `Entry.number` | Integers | Yes | Record version and original position |

## Rules and hidden logic

- Linked work stops if the lot leaves quarantine, the test or its assigned method no longer applies, a supplier or contract laboratory takes its place, or a required check fails. The test may progress to submission during the work. Its completed review ends further entry.
- The server checks the linked evidence again when saving. Return to the worksheet to see a change or restriction. Missing or incomplete batch QC permits preparatory notes only.
- The server rechecks ownership, revision, entry identity and that no newer entry has replaced this one. Guided work also requires the checklist and method in force and a current performer qualification.
- The original remains unchanged. The new entry links to it, advances the worksheet revision and records the previous and new wording, reason, actor and time (`worksheet.entry_corrected`). There is no PIN on a correction.
- A submitted worksheet needs a signed return before correction. Reviewed and cancelled records are final.

## Related pages

- [Worksheets](/worksheets/)
