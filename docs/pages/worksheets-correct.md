---
title: Correct entry
urls: worksheets:correct
views: worksheets.views.entry
templates: catalog/form.html
models: analytical.AnalyticalTest, analytical.QCBatch, worksheets.Worksheet, worksheets.Entry, worksheets.Checklist, quality.Sample, laboratory.Qualification, core.AuditEvent
reviewed: 2026-12-14
summary: Correct an entry, including a planned date or reference in free-form notes. State why. The earlier entry, qualification and resources remain on record.
---

## Common tasks

### Correct an entry

1. Check the [[Worksheet]] and [[Entry]] and, on guided work, the [[Step]].
2. Edit the [[Note]]. Give a [[Reason for correction]].
3. Select [[Correct entry]].

### Correct a plan or a site reference

1. Check [[Who can read this]] and any [[Lot export]] notice.
2. Correct the [[Planned date]] or [[Plan reference]], or check the record ID, [[Record revision]] and [[Source register]].
3. Update or clear any notation and checksum. To keep the same details, check them against the new source and select [[Keep the same notation or checksum for the new reference]].
4. Give a [[Reason for correction]] and select [[Correct entry]]. You can leave the [[Note]] unchanged.

### Clarify a departure

1. Check the existing [[Deviation]] and [[Reason for deviation]].
2. Update both as needed and explain the change under [[Reason for correction]].
3. Select [[Correct entry]].

## Good to know

- Check [[Linked test]] and [[Batch QC]] if shown. Correcting a step keeps any earlier reason it was limited to preparation.
- A correction keeps the step, sample, method and resource evidence. It records no new resource use.
- Only the current version can be corrected. Earlier wording and reasons stay visible.
- Giving a new reason alone does not change the entry. Change the note, the deviation, its explanation, a plan or a record reference.
- To remove a plan or record reference, clear all its fields. The earlier version stays in the record and in any linked lot export.

## Purpose

Keep an attributed, reasoned correction beside the original record.

## Who can use it

Sign in as the analyst who opened the worksheet. Other roles receive 403. Ineligible analysts and stale links return to the worksheet with a message.

## Layout

Check the worksheet revision and entry number above the current wording. Free-form work shows the current plan, site reference, notation and checksum if given. The reason for correction starts blank. There are no resource selectors.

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
| Who can read this, Lot export | `Worksheet.sample` | Notices | — | Analysts, reviewers, quality staff, auditors and administrators can read free-form notes. A sample includes them in the lot export |
| Planned date, Plan reference | `Entry.planned_date`, `plan_reference` | Calendar day, text up to 120 characters | Together | Optional plan for a free-form entry. The date does not schedule work or set the time of entry |
| Structure record ID, Archive record ID | `structure_record_id`, `archive_record_id` | Text up to 120 characters each | At most one | Identifier of an existing record held by the site |
| Record revision, Source register | `record_revision`, `source_register` | Text up to 80 and 120 characters respectively | Both with either ID | The version cited and the name of the register that holds it |
| Structure format, Structure notation | `structure_format`, `structure_text` | Text up to 80 and 2,000 characters respectively | Together, with a structure ID | The name of the format and one line copied exactly from the cited revision |
| Site SHA-256 | `record_sha256` | 64 hexadecimal characters | No | Checksum supplied by your site for the structure or archive record you cite |
| Keep the same notation or checksum for the new reference | — | Checkbox | Only to reuse details after a change of reference | Keeps the same text or checksum after you check the new record or format |
| Note | `Entry.note` | Text up to 4,000 characters | Yes | Correct wording |
| Deviation, Reason for deviation | `deviation`, `deviation_reason` | Text up to 1,000 characters each | Together | Keep both or leave both empty |
| Reason for correction | `correction_reason` | Text up to 2,000 characters | Yes | Explain the change |
| Expected revision and number (hidden) | `Worksheet.revision`, `Entry.number` | Integers | Yes | Record version and original position |

## Rules and hidden logic

- Only free-form notes accept plans and site references. You can give either group, both or neither. The server checks the date and each group before saving. Use one line of plain text for each reference.
- Enter only information suitable for all readers. A reference saves text. The system does not retrieve a document or check that the cited item exists.
- Copy one printable line without spaces at either end. Interior spaces, punctuation and case count. The software checks the fields and the length and characters of the checksum. Your site checks the notation and compares the checksum with its own file.
- Linked work stops if the lot leaves quarantine, the test or its assigned method no longer applies, a supplier or contract laboratory takes its place, or a required check fails. The test may progress to submission during the work. Its completed review ends further entry.
- The server checks the linked evidence again when saving. Return to the worksheet to see a change or restriction. Missing or incomplete batch QC permits preparatory notes only.
- The server rechecks ownership, revision, entry identity and that no newer entry has replaced this one. Guided work also requires the checklist and method in force and a current performer qualification.
- Omitted fields keep their previous values. Clear all related fields to remove them. A change to the ID, register or revision requires you to replace, remove or explicitly keep any previous notation and checksum. The same applies to keeping notation in a different format.
- The original remains unchanged. The new entry links to it, advances the worksheet revision and records the previous and new wording and references, reason, actor and time (`worksheet.entry_corrected`). There is no PIN on a correction.
- A submitted worksheet needs a signed return before correction. Reviewed and cancelled records are final.

## Related pages

- [Worksheets](/worksheets/)
