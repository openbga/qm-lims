---
title: Review worksheet
urls: worksheets:review
views: worksheets.views.sign
templates: ops/sign.html
models: analytical.Observation, analytical.AnalyticalTest, analytical.QCBatch, analytical.QCResult, analytical.Investigation, worksheets.Worksheet, worksheets.Entry, worksheets.Checklist, laboratory.Qualification, core.ElectronicSignature, core.AuditEvent, core.PINCredential
reviewed: 2026-12-15
summary: Sign your independent review of the submitted notes, deviations and corrections.
---

## Common tasks

### Review a submission

1. Check the worksheet number, revision, [[Title]] and all entries. Compare any dates, references, notation and [[Site SHA-256]] with the source. Spaces matter.
2. Give your [[Reason for signing]].
3. Enter your [[Signing username]] and [[Signature PIN]].
4. Select [[Sign and review]].

### Resolve a refusal

1. Read the reason under [[Not permitted]].
2. Select [[Back to record]] and check its current status.

## Good to know

- Check [[Reading in Testing]]. A review can let the analyst enter a separate number on an eligible test. That observation still needs submission and review in Testing.
- Read [[Current result]], the investigation and QC before the notes. Compare [[Changed evidence]] with the signed submission when shown. Your signature leaves the test and any investigation unchanged.
- Read the earlier entries as well as the corrections. Deviations and corrections precede the other notes.
- You cannot review your own worksheet, even if you hold both roles.
- To request changes use Return worksheet on the record. A signed review is final.

## Purpose

Sign your independent review of the submitted notes, deviations and corrections. This signature applies only to the worksheet.

## Who can use it

Sign in as the independent reviewer. Other roles receive 403. If your role is eligible but the record or your involvement prevents signing, you see the reason without a PIN control.

For a linked worksheet, anyone who recorded or submitted the test data, including earlier entries or batch QC, is excluded from both review and return. The exclusion includes everyone who submitted the linked test before a return, even after someone else resubmits it.

## Layout

The signing card identifies the worksheet, revision, meaning and analyst. When linked, test results, exceptional readings, corrections, investigation, QC and restrictions come before the notes. Differing signed evidence appears separately. Deviations and corrections lead the entries, which include earlier wording. Check the signer and the revision the signature will bind. A refusal shows **Back to record** in place of the fields.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Sign and review | Awaiting review with an independent eligible reviewer | independent reviewer | Closes the worksheet as Reviewed and shows the worksheet |
| Test, QC batch or investigation number | When linked and available | Reader | Opens the current record in Testing |
| Enroll or change your signature PIN | Signing allowed | Signer | Opens the PIN page |
| Cancel, Back to record | Form or refusal | Reader of this form | Returns without signing |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Record, revision, signer, meaning | `Worksheet.pk`, `revision`, `ElectronicSignature` | Text and integer | — | Identity, current and bound revisions and signing intent |
| Title, Format, Analyst, Opened | `title`, `checklist`, `created_by`, `created_at` | Text, person and server time | — | Worksheet and owner |
| Reading in Testing | `Checklist.allow_reading` | Text | — | Whether this version allows the original analyst to enter one manual number in Testing after independent review of a linked worksheet |
| Checklist, Document, Lot sample | `checklist`, `sample` | Text and links | — | Method version, procedure and sample when applicable |
| Current test, Current result | `Worksheet.test`, `AnalyticalTest.state`, `reportable_text`, `conforms` | Link, revision, value and unit | — | Test status and decision, or Not evaluated. A former result can remain visible after invalidation |
| Current reading | `Observation.replicate`, `value_text`, `unit` | Replicate or sample unit and value | — | A reading outside the limits of the linked test. **Not evaluated** means Testing has no decision yet |
| Current correction, Current QC correction | `Observation.supersedes`, `QCResult.supersedes`, `reason` | Earlier value, replacement and reason | — | Both values use the reading or QC check unit. For mass variation, compare the two masses here and check the percentage under **Current result** |
| Current QC batch, Current QC | `AnalyticalTest.batch`, `QCResult.value_text`, `unit` | Links, status and values | — | Batch, revision and individual checks. Missing and failed checks come first |
| Current investigation, Current restriction, Preparation only | `Investigation.phase`, `outcome`, — | Link and text | — | Any related investigation, limits on further work and their reasons |
| Changed evidence, Signed test reference | `Worksheet.submission`, `review_evidence` | References and values | — | Compare current and signed evidence. Changes can include a new lot assignment, test or lot revision, QC, investigation or testing restriction |
| Preparation at entry | `Entry.eligibility` | Text | — | Whether a required batch was missing or its checks were incomplete at the original step |
| Evidence check (hidden) | — | Text | When linked | Identifies the evidence shown. Reload and check any changes before saving |
| Entry label and revision | `Entry.number`, `worksheet_revision`, `note`, `recorded_at`, `recorded_by` | Text, time and person | — | Each version with its author and time |
| Planned date, Plan reference | `Entry.planned_date`, `plan_reference` | Day and text | — | The plan given with this version of a free-form note. Author and signature times are separate |
| Structure record ID, Archive record ID, Record revision, Source register | `structure_record_id`, `archive_record_id`, `record_revision`, `source_register` | Text | — | One site record named by its ID, revision and register |
| Structure format, Structure notation | `structure_format`, `structure_text` | Text | — | The named format and the exact line the analyst supplied for a structure record |
| Site SHA-256 | `record_sha256` | 64 hexadecimal characters | — | Checksum the site supplied for the cited structure or archive record |
| Deviation, Reason for deviation, Reason for correction | `deviation`, `deviation_reason`, `correction_reason` | Text | — | Departures and changes |
| Equipment, Reagents and standards, Reviewer qualification | `eligibility`, `Worksheet.review_evidence` | References | — | Guided work evidence when recorded |
| Reason for signing | `AuditEvent.reason` | Text up to 2,000 characters | Yes | Why you review this worksheet |
| Signing username, Signature PIN | — | Username and secret | Yes | Signed-in account and freshly entered PIN |
| Expected revision (hidden) | `Worksheet.revision` | Integer | Yes | Revision shown when the form opened |

## Rules and hidden logic

- A required QC batch must be open, match the approved method version and pass all its checks. The worksheet cannot mark any check as passed. Restrictions such as a superseded test or a failed batch can still allow a return. An out-of-specification result stays visible for independent review in Testing.
- The server rechecks linked evidence at signing. If you returned the test in another tab, reload and compare the open test with the worksheet's signed submission before reviewing the notes. The signature keeps the test evidence at this action separately from the original submission.
- The server compares the full record to the signed submission. Any reviewer qualification required by the original method version must be current and is kept with the review. The submitted version can still be reviewed if a later method or checklist has replaced it.
- The signed entry history includes any plans, site references, notation and checksums. The site keeps and verifies the original records. A planned date has no effect on the time of signing.
- Read the exceptions before the notes. Testing supplies the reading limits, decision and correction history. A passing test judged on the mean alone has no individual failure label. An earlier failed check can appear beside passing QC after a correction. The signature includes the exceptions shown for that revision. Earlier signed references stay unchanged.
- For an earlier correction that lacks a separate reading unit, the worksheet checks the test and requirement named in the signature. If they no longer match, **(unit unavailable)** appears beside each value. Check the original test in Testing.
- The server checks the role, identity, PIN and revision again. Reload a changed record before signing. Wrong PIN attempts count even when the action fails. Repeated failures can lock the PIN.
- The new state, signature and audit event (`signed.worksheet_reviewed`) commit together at the next revision. The signature keeps the signer, time, meaning and exact record. Your PIN is never shown again.

## Related pages

- [Testing](/testing/) and the linked test, QC batch and investigation records.
- [Worksheets](/worksheets/)
