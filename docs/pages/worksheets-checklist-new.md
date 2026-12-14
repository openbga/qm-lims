---
title: New checklist
urls: worksheets:checklist_new
views: worksheets.views.new_checklist
templates: catalog/form.html
models: worksheets.Checklist, catalog.MethodRevision, core.AuditEvent
reviewed: 2026-12-14
summary: Set the labels and order of the steps for one approved method version. Record a complete new checklist each time the sequence changes.
---

## Common tasks

### Write a checklist

1. Choose the [[Method version]] named by your site procedure.
2. Enter the [[Steps in order]], one label on each line.
3. Give a [[Reason for this version]] and select [[Record checklist]].

### Replace a version

1. Select the same [[Method version]].
2. Enter the complete new sequence. Include the labels that stay the same.
3. Explain the change and select [[Record checklist]].

## Good to know

- Each saved version stays as written. Record a new one to change a label or the order.
- A different quality person signs the approval. Recording a draft does not replace a checklist.
- Every guided step checks the resources required for the method version. Use a checklist only where each step can meet those requirements.

## Purpose

Record site-authored labels for an ordered sequence without changing the approved method.

## Who can use it

Sign in as an analyst or quality person. Other roles have no action and receive 403.

## Layout

The method selector comes before the ordered steps and the reason. **Cancel** and **Record checklist** end the form.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Record checklist | Always | Analyst, quality | Creates the next draft and opens it for inspection |
| Cancel | Always | Analyst, quality | Leaves without creating a draft |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Method version | `Checklist.method` | Choice | Yes | Approved method version currently in force |
| Steps in order | `steps` | Text, up to 20,100 characters | Yes | 1 to 100 lines after blank lines are removed. Each label can have up to 200 characters |
| Reason for this version | `AuditEvent.reason` | Text up to 2,000 characters | Yes | Why the first or replacement version is needed |

## Rules and hidden logic

- The server trims spaces at the ends of labels and keeps their order. It checks the approved method content and effective period again before recording.
- Checklist versions count separately for each method version. The new version keeps a reference to the approved content, your name, server time and reason (`worksheet.checklist_created`). No PIN is needed for a draft.
- Approval of a later version closes earlier checklists to new entries. Submitted worksheets retain their original versions for review.

## Related pages

- [Checklists](/worksheets/checklists/)
- [Methods](/catalog/methods/)
