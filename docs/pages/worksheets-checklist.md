---
title: Checklist
urls: worksheets:checklist
views: worksheets.views.checklist
templates: ops/record.html
models: worksheets.Checklist, catalog.MethodRevision, laboratory.Qualification, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-14
summary: Read the ordered labels, the associated method version and the approval record. A qualified analyst can open a worksheet from a current checklist.
---

## Common tasks

### Check the sequence

1. Compare the [[Method version]] and [[Document]] with your site record.
2. Read the [[Steps in order]] and check [[Reading in Testing]]. Check [[Signatures]] for the approval.

### Begin guided work

1. Select [[New worksheet]] on a current checklist.
2. Confirm the preselected [[Worksheet format]] before opening the worksheet.

### Approve an independent draft

1. Check the labels and their order.
2. Select [[Approve checklist]]. Review the consequences for earlier worksheets before signing.

## Good to know

- For a reading linked to this checklist, start with [[Open guided worksheet]] on the assigned test. A worksheet opened here has no test link.
- Nobody can edit a saved checklist. Changes need a new version.
- The person who wrote it cannot approve it, even with the quality role.
- Approval replaces earlier versions for the same method version. Retired methods and superseded checklists cannot start new work.

## Purpose

Check the identity and history of a site checklist before approving or using it.

## Who can use it

Sign in as an analyst, reviewer, quality person, auditor or administrator. A signed-in account without a laboratory role receives 403. Actions depend on your role and the current status.

## Layout

The heading shows the method, checklist version, CL-number, status and revision. **Details** gives the method and author. **Steps in order** lists all labels. **Signatures** and the audit history follow, with empty states if no signature or event exists.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Method version | Always | Reader | Opens the catalog method |
| Approve checklist | Draft, method current, no later approved version | Independent quality person | Opens the signing form |
| New worksheet | Current approved checklist | Analyst qualified to perform the method | Opens the worksheet form with this version selected |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Checklist, Revision | `Checklist.pk`, `revision` | Identifier, integer | — | Record and version of the record signed |
| Status | `approved_at`, `method`, `version` | Text | — | Draft, Approved, Superseded or Method retired |
| Method version, Document | `method`, `MethodRevision.document_ref` | Link, text | — | Exact method version and document reference |
| Checklist version | `version` | Integer | — | Sequence for this method version |
| Reading in Testing | `Checklist.allow_reading` | Text | — | Whether this version allows the original analyst to enter one manual number in Testing after independent review of a linked worksheet |
| Created by, Created | `created_by`, `created_at` | Person and server time | — | Checklist author and creation |
| Step, Label | `steps` | Number and text | — | One label per step, in order |
| Signatures and history | `ElectronicSignature`, `AuditEvent` | Records | — | Signer, meaning, time, record, bound revision, content hash, actions and reasons |

## Rules and hidden logic

- The reading option is for one direct numeric manufacturing test on non-biological material. Test and result checks still apply. If any worksheet step used equipment or stock, record its use and enter observations on the ordinary test form.
- A refusal replaces an unavailable action for the role. Opening the page signs nothing.
- A later approved checklist supersedes an earlier draft as well as an earlier approval. The checklist never extends a method's effective period.

## Related pages

- [Testing](/testing/)
- [Checklists](/worksheets/checklists/)
- [Worksheets](/worksheets/)
