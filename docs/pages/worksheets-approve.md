---
title: Approve checklist
urls: worksheets:approve
views: worksheets.views.approve
templates: ops/sign.html
models: worksheets.Checklist, catalog.MethodRevision, core.ElectronicSignature, core.AuditEvent, core.PINCredential
reviewed: 2026-12-14
summary: Quality signs the exact steps, method version and reading option. Approval immediately replaces earlier checklists for that method version.
---

## Common tasks

### Sign an approval

1. Compare the document, method, checklist version and each ordered label to your site record.
2. Check [[Reading in Testing]]. Approve the option only for a direct numeric manufacturing test on non-biological material, with preparatory steps that use no equipment or stock.
3. Give your [[Reason for signing]], [[Signing username]] and [[Signature PIN]].
4. Select [[Sign and approve]].

### Resolve a refusal

1. Read the reason under [[Not permitted]].
2. Select [[Back to record]]. If you wrote the checklist, another quality person must sign.

## Good to know

- This approval leaves the catalog method unchanged. It cannot sign a result or replace the separate review in Testing.
- Open worksheets on an earlier checklist can be cancelled but cannot take more entries or be submitted. Previously submitted work can still be reviewed.
- The signature binds the checklist content. Change a label by recording a new version.

## Purpose

Authorize a site's ordered steps for an existing approved method version.

## Who can use it

Sign in as a quality person who did not write the draft. Other roles have no action and receive 403. A refused signer sees the reason without a PIN field.

## Layout

A signing card shows the record, revision, meaning, method and every ordered step. When the reading option is on, the approval statement names it. The signer, bound revision and PIN link appear above the fields. A refusal shows **Back to record**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Sign and approve | Current method, independent draft and no later approval | Quality | Freezes this version, confirms approval and returns to the checklist |
| Enroll or change your signature PIN | Signing allowed | Quality | Opens the PIN page |
| Cancel, Back to record | Form or refusal | Quality | Returns without signing |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Record, revision, meaning and signer | `Checklist.pk`, `revision`, `ElectronicSignature` | Identity and integer | — | Current record, approval and signing identity |
| Method version, Document, Checklist version | `method`, `MethodRevision.document_ref`, `version` | Text, integer | — | What this version covers |
| Reading in Testing | `Checklist.allow_reading` | Text | — | Whether this version allows the original analyst to enter one manual number in Testing after independent review of a linked worksheet |
| Created by, Created, Step | `created_by`, `created_at`, `steps` | Person, time, text | — | Author, creation time and all ordered labels |
| Reason for signing | `AuditEvent.reason` | Text up to 2,000 characters | Yes | Basis for approval |
| Signing username, Signature PIN | — | Username and secret | Yes | Your signed-in account and a freshly entered PIN |
| Expected revision (hidden) | `Checklist.revision` | Integer | Yes | Revision shown when the form opened |

## Rules and hidden logic

- The server rechecks independence, the draft revision, any later approval and the method's effective period and approved content. Reload a changed record before signing.
- A wrong PIN counts even when approval fails. Repeated failures can lock the PIN. Enter it again for every attempt.
- The signature includes the reading option. When enabled, the analyst must still start the worksheet from an eligible assigned test. An older or superseded checklist cannot grant this option later.
- Approval, signature and audit event (`signed.checklist_approved`) commit together at the next revision. Earlier checklists keep their contents.

## Related pages

- [Checklists](/worksheets/checklists/)
- [Worksheets](/worksheets/)
