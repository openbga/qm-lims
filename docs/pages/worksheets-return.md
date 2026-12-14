---
title: Return worksheet
urls: worksheets:return
views: worksheets.views.sign
templates: ops/sign.html
models: worksheets.Worksheet, worksheets.Entry, worksheets.Checklist, laboratory.Qualification, core.ElectronicSignature, core.AuditEvent, core.PINCredential
reviewed: 2026-12-14
summary: Return submitted work to its analyst with a signed explanation of what needs correction.
---

## Common tasks

### Request a correction

1. Check the worksheet number, revision, [[Title]] and all entries.
2. Give your [[Reason for signing]] and explain what needs correction.
3. Enter your [[Signing username]] and [[Signature PIN]].
4. Select [[Sign and return]].

### Resolve a refusal

1. Read the reason under [[Not permitted]].
2. Select [[Back to record]] and check its current status.

## Good to know

- The analyst sees your reason on the returned worksheet. Give enough detail to identify what needs attention.
- You cannot return your own worksheet, even if you hold both roles.
- The submitted version stays signed. The analyst must change the record before submitting it again.

## Purpose

Return submitted work to its analyst with a signed explanation of what needs correction. This signature applies only to the worksheet.

## Who can use it

Sign in as the independent reviewer. Other roles receive 403. If your role is eligible but the record or your involvement prevents signing, you see the reason without a PIN control.

## Layout

The signing card identifies the worksheet, revision, meaning and analyst. The entries include prior wording, with deviations and corrections first. Check the signer and the revision the signature will bind. A refusal shows **Back to record** in place of the fields.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Sign and return | Awaiting review with an independent eligible reviewer | independent reviewer | Returns the worksheet to its analyst and shows the worksheet |
| Enroll or change your signature PIN | Signing allowed | Signer | Opens the PIN page |
| Cancel, Back to record | Form or refusal | Reader of this form | Returns without signing |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Record, revision, signer, meaning | `Worksheet.pk`, `revision`, `ElectronicSignature` | Text and integer | — | Identity, current and bound revisions and signing intent |
| Title, Format, Analyst, Opened | `title`, `checklist`, `created_by`, `created_at` | Text, person and server time | — | Worksheet and owner |
| Checklist, Document, Lot sample | `checklist`, `sample` | Text and links | — | Method version, procedure and sample when applicable |
| Entry label and revision | `Entry.number`, `worksheet_revision`, `note`, `recorded_at`, `recorded_by` | Text, time and person | — | Each version with its author and time |
| Deviation, Reason for deviation, Reason for correction | `deviation`, `deviation_reason`, `correction_reason` | Text | — | Departures and changes |
| Equipment, Reagents and standards, Reviewer qualification | `eligibility`, `Worksheet.review_evidence` | References | — | Guided work evidence when recorded |
| Reason for signing | `AuditEvent.reason` | Text up to 2,000 characters | Yes | Why you return this worksheet |
| Signing username, Signature PIN | — | Username and secret | Yes | Signed-in account and freshly entered PIN |
| Expected revision (hidden) | `Worksheet.revision` | Integer | Yes | Revision shown when the form opened |

## Rules and hidden logic

- The server checks the original submission and keeps any required reviewer qualification. A retired method or checklist still allows a decision on submitted work. If the original version has since gone out of force, the analyst can cancel the returned worksheet but cannot add more work.
- The server checks the role, identity, PIN and revision again. Reload a changed record before signing. Wrong PIN attempts count even when the action fails. Repeated failures can lock the PIN.
- The new state, signature and audit event (`signed.worksheet_returned`) commit together at the next revision. The signature keeps the signer, time, meaning and exact record. Your PIN is never shown again.

## Related pages

- [Worksheets](/worksheets/)
