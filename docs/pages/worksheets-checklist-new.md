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
3. Leave [[Allow one manual reading in Testing after worksheet review]] off unless your site has selected this option for a direct numeric manufacturing test on non-biological material.
4. Give a [[Reason for this version]] and select [[Record checklist]].

### Replace a version

1. Select the same [[Method version]].
2. Enter the complete new sequence. Include the labels that stay the same.
3. Explain the change and select [[Record checklist]].

## Good to know

- The reading option requires steps that use no equipment or stock. Always record resources actually used. The observation itself stays in Testing.
- Each saved version stays as written. Record a new one to change a label or the order.
- A different quality person signs the approval. Recording a draft does not replace a checklist.
- Every guided step checks the resources required for the method version. Use a checklist only where each step can meet those requirements.

## Purpose

Record site-authored labels for an ordered sequence without changing the approved method.

## Who can use it

Sign in as an analyst or quality person. Other roles have no action and receive 403.

## Layout

The method selector comes before the ordered steps, the reading option and the reason. **Cancel** and **Record checklist** end the form.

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
| Allow one manual reading in Testing after worksheet review | `Checklist.allow_reading` | Checkbox | No | Off by default. Quality reviews and signs the choice with this version. Earlier versions retain their original settings |
| Reason for this version | `AuditEvent.reason` | Text up to 2,000 characters | Yes | Why the first or replacement version is needed |

## Rules and hidden logic

- The reading option excludes methods requiring an instrument, stock or listed resources, a calculation, a file import or a plate count. Leave the box clear for those methods. The site decides whether the material and method are suitable. The server does not infer that from the labels.
- The option applies only to a worksheet opened from an eligible original lot test. Testing checks the assigned requirement, passing QC and current eligibility when a number is entered. A worksheet never supplies a number.
- The server trims spaces at the ends of labels and keeps their order. It checks the approved method content and effective period again before recording.
- Checklist versions count separately for each method version. The new version keeps a reference to the approved content, your name, server time and reason (`worksheet.checklist_created`). No PIN is needed for a draft.
- Approval of a later version closes earlier checklists to new entries. Submitted worksheets retain their original versions for review.

## Related pages

- [Checklists](/worksheets/checklists/)
- [Methods](/catalog/methods/)
