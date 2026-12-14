---
title: Submit worksheet
urls: worksheets:submit
views: worksheets.views.sign
templates: ops/sign.html
models: worksheets.Worksheet, worksheets.Entry, worksheets.Checklist, laboratory.Qualification, core.ElectronicSignature, core.AuditEvent, core.PINCredential
reviewed: 2026-12-14
summary: Confirm the entries are complete and ready for independent review.
---

## Common tasks

### Check the entries before submission

1. Check the worksheet number, revision, [[Title]] and all entries.
2. Give your [[Reason for signing]].
3. Enter your [[Signing username]] and [[Signature PIN]].
4. Select [[Sign and submit]].

### Resolve a refusal

1. Read the reason under [[Not permitted]].
2. Select [[Back to record]] and check its current status.

## Good to know

- All guided steps must be recorded. Free-form work needs at least one entry.
- A returned worksheet needs a correction or a new entry before you can submit it again.
- The record waits for review. You can make no further changes unless a reviewer returns it.

## Purpose

Confirm the entries are complete and ready for independent review. This signature applies only to the worksheet.

## Who can use it

Sign in as the analyst who opened the worksheet. Other roles receive 403. If your role is eligible but the record or your involvement prevents signing, you see the reason without a PIN control.

## Layout

The signing card identifies the worksheet, revision, meaning and analyst. The entries include prior wording, with deviations and corrections first. Check the signer and the revision the signature will bind. A refusal shows **Back to record** in place of the fields.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Sign and submit | Open or returned worksheet ready for review | analyst who opened the worksheet | Changes the status to Awaiting review and shows the worksheet |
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
| Reason for signing | `AuditEvent.reason` | Text up to 2,000 characters | Yes | Why you submit this worksheet |
| Signing username, Signature PIN | — | Username and secret | Yes | Signed-in account and freshly entered PIN |
| Expected revision (hidden) | `Worksheet.revision` | Integer | Yes | Revision shown when the form opened |

## Rules and hidden logic

- The method and checklist must still apply to guided work and your qualification to perform the method must be current. Your signature freezes the complete entry history, the checklist and any sample reference.
- The server checks the role, identity, PIN and revision again. Reload a changed record before signing. Wrong PIN attempts count even when the action fails. Repeated failures can lock the PIN.
- The new state, signature and audit event (`signed.worksheet_submitted`) commit together at the next revision. The signature keeps the signer, time, meaning and exact record. Your PIN is never shown again.

## Related pages

- [Worksheets](/worksheets/)
