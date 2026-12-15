---
title: Worksheet
urls: worksheets:detail
views: worksheets.views.detail
templates: worksheets/detail.html, ops/record.html
models: worksheets.ReadingOrigin, analytical.Observation, analytical.AnalyticalTest, analytical.QCBatch, analytical.QCResult, analytical.Investigation, worksheets.Worksheet, worksheets.Entry, worksheets.Checklist, quality.Sample, catalog.MethodRevision, laboratory.Qualification, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-15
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

1. Compare [[Current result]], readings and QC with any earlier signed evidence. Check corrected values and reasons before [[Deviations and corrections]].
2. Read all [[Entries]], including earlier versions. Check plans and site references in free-form notes, or equipment, stock and qualifications for guided work.
3. Select [[Review worksheet]] to sign the review or [[Return worksheet]] to request a correction.

### Record a reading after review

1. Check [[Reading in Testing]] and the linked test. If offered, select [[Record reading in Testing]].
2. Type the value and original record in Testing. Record all equipment and stock used. Select [[Record observation]].
3. Use [[Original observation]] to find the first reading. If it says [[Corrected in Testing]], check the later value on the test.

### Close unfinished work

1. On your open or returned worksheet choose [[More]], then [[Cancel worksheet]].
2. State why you are stopping and sign. The recorded work stays visible.

## Good to know

- Select [[Current test]] to record or review observations in Testing. [[Not evaluated]] means there is no test decision.
- Under [[Preparation at entry]], a step keeps the reason it was limited to preparation, even after QC passes.
- Corrections keep the original text, any plan and site reference, author, time and resource use. Earlier entries are marked. Check the spacing within IDs when comparing versions.
- If the checklist or method goes out of force, open work takes no more entries. The analyst can sign a cancellation. A submitted worksheet can still be reviewed.
- Notes and signatures support the record. They do not satisfy a testing requirement, use sample material or change a signed lot decision.

## Purpose

Follow one worksheet from opening to a signed review or cancellation.

## Who can use it

Sign in as an analyst, reviewer, quality person, auditor or administrator. A signed-in account without a laboratory role receives 403. Only the analyst who opened the worksheet may record, correct, submit or cancel it. A different reviewer handles a submission. For a linked worksheet, anyone who recorded or submitted the test data, including earlier entries or batch QC, is excluded from both review and return. The exclusion includes everyone who submitted the linked test before a return, even after someone else resubmits it. Other roles do not see those controls.

## Layout

The title, WS-number, status, revision and actions come first. A returned or cancelled record shows the reason. **Details** starts with any linked test, result, investigation, QC and restrictions. It shows earlier signed evidence separately if that differs. It then gives the analyst, format, any checklist and lot sample, and the next guided step when available. **Deviations and corrections** appears before the full chronological **Entries**. A new worksheet shows “No entries recorded yet.” **Signatures** and audit history follow.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Test, QC batch or investigation number | When linked and available | Reader | Opens the current record in Testing |
| Checklist, Lot sample, qualification | When recorded | Reader | Opens the checklist, lot or qualification |
| Deviation or correction label | When present | Reader | Jumps to the entry |
| Record next step, Record entry | Open or returned, permission to continue | Original analyst | Opens the next guided step or a free note |
| Correct entry | Current entry on editable work | Original analyst | Opens a correction with the current wording and references |
| Submit worksheet | Ready for review, with a change since any return | Original analyst | Opens the submission signature |
| More, Cancel worksheet | Open or returned | Original analyst | Opens the cancellation signature |
| Record reading in Testing | Eligible reviewed worksheet on an open test with the option approved and no observation | Original analyst | Opens a blank manual entry on the linked test. A restriction can appear instead |
| Original observation | A reading came from this worksheet | Reader | Opens the original observation on the linked test, including after correction |
| Review worksheet | Awaiting review, independent and eligible evidence | Eligible reviewer | Opens the review signature |
| Return worksheet | Awaiting review and independent, even if a testing restriction stops review | Eligible reviewer | Opens the return signature |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Title, number, revision, status | `Worksheet.title`, `pk`, `revision`, `state` | Text and numbers | — | Worksheet identity and current stage |
| Format, Analyst, Opened | `checklist`, `created_by`, `created_at` | Text, person, server time | — | Guided or Free-form, owner and opening |
| Reading in Testing | `Checklist.allow_reading` | Text | — | Whether this version allows the original analyst to enter one manual number in Testing after independent review of a linked worksheet |
| Original observation | `ReadingOrigin.observation`, `worksheet_revision` | Link, number and unit | — | First recorded value from this reviewed revision. Corrected in Testing flags a later correction. Use the test record for the current result |
| Checklist, Document, Next step | `Checklist.method`, `MethodRevision.document_ref`, `Checklist.steps` | Link and text | — | Fixed method and checklist versions, step due |
| Lot sample | `Worksheet.sample` | Link | — | Sample reference and lot number |
| Current test, Current result | `Worksheet.test`, `AnalyticalTest.state`, `reportable_text`, `conforms` | Link, revision, value and unit | — | Test status and decision, or Not evaluated. A former result can remain visible after invalidation |
| Current reading | `Observation.replicate`, `value_text`, `unit` | Replicate or sample unit and value | — | A reading outside the limits of the linked test. **Not evaluated** means Testing has no decision yet |
| Current correction, Current QC correction | `Observation.supersedes`, `QCResult.supersedes`, `reason` | Earlier value, replacement and reason | — | Both values use the reading or QC check unit. For mass variation, compare the two masses here and check the percentage under **Current result** |
| Current QC batch, Current QC | `AnalyticalTest.batch`, `QCResult.value_text`, `unit` | Links, status and values | — | Batch, revision and individual checks. Missing and failed checks come first |
| Current investigation, Current restriction, Preparation only | `Investigation.phase`, `outcome`, — | Link and text | — | Any related investigation, limits on further work and their reasons |
| Changed evidence, Signed test reference | `Worksheet.submission`, `review_evidence` | References and values | — | Compare current and signed evidence. Changes can include a new lot assignment, test or lot revision, QC, investigation or testing restriction |
| Preparation at entry | `Entry.eligibility` | Text | — | Whether a required batch was missing or its checks were incomplete at the original step |
| Entries | `Entry.number`, `worksheet_revision`, `note`, `recorded_at`, `recorded_by` | Number, text, time and person | — | Each entry as recorded and any later version |
| Planned date, Plan reference | `Entry.planned_date`, `plan_reference` | Day and text | — | The plan given with this version of a free-form note. Author and signature times are separate |
| Structure record ID, Archive record ID, Record revision, Source register | `structure_record_id`, `archive_record_id`, `record_revision`, `source_register` | Text | — | One site record named by its ID, revision and register |
| Structure format, Structure notation | `structure_format`, `structure_text` | Text | — | The named format and the exact line the analyst supplied for a structure record |
| Site SHA-256 | `record_sha256` | 64 hexadecimal characters | — | Checksum the site supplied for the cited structure or archive record |
| Deviation, Reason for deviation, Reason for correction | `deviation`, `deviation_reason`, `correction_reason` | Text | — | What departed from the expected work and why, or why the entry changed |
| Analyst qualification, Equipment, Reagents and standards | `eligibility` | References | — | Evidence of the original guided step |
| Reviewer qualification | `Worksheet.review_evidence` | Link | — | Qualification used when the method requires one |
| Signatures and history | `ElectronicSignature`, `AuditEvent` | Records | — | Signers, meanings, times, revisions, hashes, changes and reasons |

## Rules and hidden logic

- A planned date uses the laboratory’s date format. Check the same day in YYYY-MM-DD format when correcting or signing.
- Linked work stops if the lot leaves quarantine, the test or its assigned method no longer applies, a supplier or contract laboratory takes its place, or a required check fails. The original link stays visible. After test review, the analyst cannot enter, correct or submit further notes.
- A required QC batch must be open, match the approved method version and pass all its checks. The worksheet cannot mark any check as passed. Missing or incomplete QC allows preparatory notes. Test restrictions can still allow return or cancellation.
- Read the exceptions before the notes. Testing supplies the reading limits, decision and correction history. A passing test judged on the mean alone has no individual failure label. An earlier failed check can appear beside passing QC after a correction. The signature includes the exceptions shown for that revision. Earlier signed references stay unchanged.
- For an earlier correction that lacks a separate reading unit, the worksheet checks the test and requirement named in the signature. If they no longer match, **(unit unavailable)** appears beside each value. Check the original test in Testing.
- The server checks current evidence at each save. A later test change cannot rewrite a signed submission. Test signatures, results and open investigations remain in Testing.
- The reading option requires a current approved checklist, one direct numeric replicate on the original lot test and no equipment or stock use on the steps. Any earlier observation or change to the reviewed test, assignment, lot revision or QC evidence stops this route. Use Testing for other observations.
- The bench checks the analyst and resources again when recording the observation. A linked reading adds an audit event (`worksheet.reading_recorded`) and a permanent link in the lot export. It leaves the signed worksheet unchanged. Review the test separately.
- A free-form entry can give a planned date and reference and cite one site record. These details do not schedule work. The site keeps the original. Check any copied notation and checksum against the cited revision. The worksheet keeps those details with each entry and correction.
- Guided work requires all steps in order and an active checklist and method. Free-form work needs at least one entry for submission.
- Submitted work takes no edits until returned. Review and return need an independent reviewer and the qualification the original method version requires. A returned worksheet needs a new entry or correction before resubmission.
- Reviewed and cancelled records are final. Opening a worksheet signs nothing. A worksheet with a lot sample travels with that lot's complete record.

## Related pages

- [Testing](/testing/) and the linked test, QC batch and investigation records.
- [Worksheets](/worksheets/)
- [Checklists](/worksheets/checklists/)
- [Material lots](/lots/)
