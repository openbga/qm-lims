---
title: Record next step or Record entry
urls: worksheets:entry
views: worksheets.views.entry
templates: catalog/form.html
models: analytical.AnalyticalTest, analytical.QCBatch, worksheets.Worksheet, worksheets.Entry, worksheets.Checklist, quality.Sample, laboratory.Qualification, laboratory.ResourceUse, core.AuditEvent
reviewed: 2026-12-15
summary: Add the next guided step or a free-form note. Free-form notes can include a planned date and a reference to an existing site record.
---

## Common tasks

### Record guided work

1. Check the [[Worksheet]], [[Checklist]] and [[Step]].
2. Enter a [[Note]]. Select every item used under [[Equipment used]] and [[Reagent and standard lots used]] where shown.
3. Enter any [[Deviation]] and [[Reason for deviation]].
4. Select [[Record next step]].

### Keep a free-form note

1. Check [[Who can read this]], any [[Lot sample]] and the [[Lot export]] notice if shown.
2. Enter a [[Note]]. Include any [[Deviation]] with its reason.
3. For a plan, give both [[Planned date]] and [[Plan reference]].
4. Select [[Record entry]].

### Cite a site record in a free-form note

1. Enter a [[Note]] and give either [[Structure record ID]] or [[Archive record ID]].
2. Add [[Record revision]] and [[Source register]]. Use a separate entry for another record.
3. If needed, copy the [[Structure format]] and [[Structure notation]] together. For either record type you can add its [[Site SHA-256]].
4. Select [[Record entry]].

## Good to know

- A plan leaves the time of entry unchanged. The site keeps the original record and checks any notation or checksum.
- On a linked worksheet, check [[Batch QC]]. A step under [[Preparation only]] keeps the reason even when QC later passes.
- You can record work that produces no result. Test results, system suitability and required checks stay in Testing.
- Each guided step checks your qualification and any resources used. A required item must be selected. A refused use leaves the entry unsaved.
- Enter the deviation and its reason together or leave both blank. This note does not open an investigation or place a hold.

## Purpose

Add a contemporaneous note with the analyst and server time to the worksheet.

## Who can use it

Sign in as the analyst who opened the worksheet. Other roles receive 403. Other analysts, or the owner of a closed record, return to the worksheet with a reason.

## Layout

The record identifies the worksheet revision, entry number, checklist and step for guided work, and any sample. In free-form work, **Who can read this** names the readers and **Lot export** appears when there is a sample. The note and deviation fields come before any resource choices or the sections for a plan, an existing record and details from the cited copy. **Cancel** and the record button end the form.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Record next step | Next step available on guided work | Original analyst | Records the step and any resource use, then returns to the worksheet |
| Record entry | Editable free-form worksheet | Original analyst | Adds a note with any plan and record reference, then returns to the worksheet |
| Cancel | Always | Original analyst | Leaves without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Worksheet, Revision, Entry | `Worksheet.pk`, `revision`, `Entry.number` | Text and integers | — | Record and next numbered entry |
| Checklist, Step, Lot sample | `Worksheet.checklist`, `Checklist.steps`, `Worksheet.sample` | Text | — | Guided label and any sample reference |
| Linked test, Batch QC, Preparation only | `Worksheet.test`, `AnalyticalTest.batch` | References and text | — | Test number, code and revision, batch status and any reason work is limited to preparation |
| Evidence check (hidden) | — | Text | When linked | Identifies the evidence shown. Reload and check any changes before saving |
| Who can read this, Lot export | `Worksheet.sample` | Notices | — | Analysts, reviewers, quality staff, auditors and administrators can read free-form notes. A sample includes them in the lot export |
| Planned date, Plan reference | `Entry.planned_date`, `plan_reference` | Calendar day, text up to 120 characters | Together | Optional plan for a free-form entry. The date does not schedule work or set the time of entry |
| Structure record ID, Archive record ID | `structure_record_id`, `archive_record_id` | Text up to 120 characters each | At most one | Identifier of an existing record held by the site |
| Record revision, Source register | `record_revision`, `source_register` | Text up to 80 and 120 characters respectively | Both with either ID | The version cited and the name of the register that holds it |
| Structure format, Structure notation | `structure_format`, `structure_text` | Text up to 80 and 2,000 characters respectively | Together, with a structure ID | The name of the format and one line copied exactly from the cited revision |
| Site SHA-256 | `record_sha256` | 64 hexadecimal characters | No | Checksum supplied by your site for the structure or archive record you cite |
| Note | `Entry.note` | Text up to 4,000 characters | Yes | What happened |
| Deviation, Reason for deviation | `deviation`, `deviation_reason` | Text up to 1,000 characters each | Together | Describe the departure and why it occurred |
| Equipment used | `eligibility`, `ResourceUse.equipment` | Multiple selection | As required | All instruments used for the step |
| Reagent and standard lots used | `eligibility`, `ResourceUse.reagent_lot` | Multiple selection | As required | All lots used for the step |
| Expected revision and number (hidden) | `Worksheet.revision`, `Entry.number` | Integers | Yes | Revision shown and position in order |

## Rules and hidden logic

- A missing instrument check prevents use when the approved version requires a pass for the current interval. A failure takes the instrument out of service. After maintenance or a repair, the [equipment record](/laboratory/equipment/) shows whether a later passing check or an independently accepted passing calibration is also required.

- Only free-form notes accept plans and site references. You can give either group, both or neither. The server checks the date and each group before saving. Use one line of plain text for each reference.
- Enter only information suitable for all readers. A reference saves text. The system does not retrieve a document or check that the cited item exists.
- Copy one printable line without spaces at either end. Interior spaces, punctuation and case count. The software checks the fields and the length and characters of the checksum. Your site checks the notation and compares the checksum with its own file.
- Linked work stops if the lot leaves quarantine, the test or its assigned method no longer applies, a supplier or contract laboratory takes its place, or a required check fails. The test may progress to submission during the work. Its completed review ends further entry.
- The server checks the linked evidence again when saving. Return to the worksheet to see a change or restriction. Missing or incomplete batch QC permits preparatory notes only.
- Only open and returned worksheets take entries. The server rechecks the revision and position. A completed checklist takes no extra step.
- The original method and checklist must remain in force. The analyst needs a current approved qualification to perform that method. Each selection must be eligible and satisfy the version's suitable-resource restrictions and required lines. A bench refusal is audited separately.
- Free-form entries cannot record equipment or stock use. A sample reference records no consumption.
- **Resource use** lists the equipment and reagent lots recorded on guided steps. An impact assessment of a resource used in the period can find the linked test or, for a worksheet naming only a sample, its lot.
- Each save keeps the analyst and server time, advances the worksheet revision and records `worksheet.entry_recorded`. No PIN is needed for a note.

## Related pages

- [Worksheets](/worksheets/)
- [Resource use](/laboratory/uses/)
- [Resource use](/laboratory/uses/)
