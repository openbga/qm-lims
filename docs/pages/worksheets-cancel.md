---
title: Cancel worksheet
urls: worksheets:cancel
views: worksheets.views.sign
templates: ops/sign.html
models: analytical.Observation, analytical.AnalyticalTest, analytical.QCBatch, analytical.QCResult, analytical.Investigation, worksheets.Worksheet, worksheets.Entry, worksheets.Checklist, laboratory.Qualification, core.ElectronicSignature, core.AuditEvent, core.PINCredential
reviewed: 2026-12-15
summary: Close unfinished work with a signed reason. Earlier entries and signatures remain visible.
---

## Common tasks

### Stop work on a worksheet

1. Check the worksheet number, revision, [[Title]] and all entries. Compare any dates, references, notation and [[Site SHA-256]] with the source. Spaces matter.
2. Give your [[Reason for signing]].
3. Enter your [[Signing username]] and [[Signature PIN]].
4. Select [[Sign and cancel]].

### Resolve a refusal

1. Read the reason under [[Not permitted]].
2. Select [[Back to record]] and check its current status.

## Good to know

- A cancelled worksheet cannot be used for a reading even if [[Reading in Testing]] shows the checklist allows it.
- Check [[Current test]] and its restrictions if shown. Cancellation records the current evidence and leaves Testing unchanged.
- A cancellation is final. It cannot be undone.
- You can cancel an open or returned record even when the checklist is no longer available or your method qualification has expired.
- The lot keeps the link if a sample is named. Cancelling changes no test or lot decision.

## Purpose

Close unfinished work with a signed reason. Earlier entries and signatures remain visible. This signature applies only to the worksheet.

## Who can use it

Sign in as the analyst who opened the worksheet. Other roles receive 403. If your role is eligible but the record or your involvement prevents signing, you see the reason without a PIN control.

## Layout

The signing card identifies the worksheet, revision, meaning and analyst. When linked, test results, exceptional readings, corrections, investigation, QC and restrictions come before the notes. Differing signed evidence appears separately. Deviations and corrections lead the entries, which include earlier wording. Check the signer and the revision the signature will bind. A refusal shows **Back to record** in place of the fields.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Sign and cancel | Open or returned worksheet | analyst who opened the worksheet | Closes the worksheet as Cancelled and shows the worksheet |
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
| Reason for signing | `AuditEvent.reason` | Text up to 2,000 characters | Yes | Why you cancel this worksheet |
| Signing username, Signature PIN | — | Username and secret | Yes | Signed-in account and freshly entered PIN |
| Expected revision (hidden) | `Worksheet.revision` | Integer | Yes | Revision shown when the form opened |

## Rules and hidden logic

- You can cancel the worksheet even if its linked test can no longer take work. The link remains with the original test.
- The server rechecks linked evidence at signing. If you added the test to a QC batch in another tab, reload and check the batch before signing the cancellation. The signature keeps the test reference and revision, assignment, method, current evaluation and batch QC evidence.
- Only the original analyst may cancel. A submitted worksheet needs a signed return first. A reviewed record cannot be cancelled. No entry is required, and the complete history is retained.
- The signed entry history includes any plans, site references, notation and checksums. The site keeps and verifies the original records. A planned date has no effect on the time of signing.
- Read the exceptions before the notes. Testing supplies the reading limits, decision and correction history. A passing test judged on the mean alone has no individual failure label. An earlier failed check can appear beside passing QC after a correction. The signature includes the exceptions shown for that revision. Earlier signed references stay unchanged.
- For an earlier correction that lacks a separate reading unit, the worksheet checks the test and requirement named in the signature. If they no longer match, **(unit unavailable)** appears beside each value. Check the original test in Testing.
- The server checks the role, identity, PIN and revision again. Reload a changed record before signing. Wrong PIN attempts count even when the action fails. Repeated failures can lock the PIN.
- The new state, signature and audit event (`signed.worksheet_cancelled`) commit together at the next revision. The signature keeps the signer, time, meaning and exact record. Your PIN is never shown again.

## Related pages

- [Testing](/testing/) and the linked test, QC batch and investigation records.
- [Worksheets](/worksheets/)
