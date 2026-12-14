---
title: New worksheet
urls: worksheets:new
views: worksheets.views.new_worksheet
templates: catalog/form.html
models: worksheets.Worksheet, worksheets.Checklist, catalog.MethodRevision, quality.Sample, laboratory.Qualification, core.AuditEvent
reviewed: 2026-12-14
summary: Open a worksheet for your own notes or follow a site checklist. You can name a lot sample so the notes appear on the lot record.
---

## Common tasks

### Start development notes

1. Give the record a [[Title]]. Leave [[Worksheet format]] at [[Free-form notes]].
2. Enter a [[Reason for opening]] and select [[Open worksheet]].

### Start guided work

1. Check the method version and checklist version under [[Worksheet format]].
2. Enter a [[Title]]. If the notes concern a sample, find it by reference or lot number under [[Lot sample]].
3. Enter a [[Reason for opening]] and select [[Open worksheet]].

## Good to know

- The title, format, method version and sample stay fixed. If one is wrong, cancel the worksheet with a reason and open another.
- Naming a sample adds the record to that lot and its export. It records no sample use.
- Guided work needs a current qualification to perform the method. Neither format provides an analytical result.

## Purpose

Open a supporting record for one analyst. Leave out personal details, credentials and other sensitive information.

## Who can use it

Sign in as an analyst. Other roles have no action and receive 403.

## Layout

The four fields are followed by **Cancel** and **Open worksheet**. Opening from a checklist selects it for you.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Open worksheet | Always | Analyst | Records an open worksheet and shows its number on the new record |
| Cancel | Always | Analyst | Leaves without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Title | `Worksheet.title` | Text up to 160 characters | Yes | A short description of the work |
| Worksheet format | `checklist` | Choice | No | Free-form notes by default, or one currently approved checklist |
| Lot sample | `sample` | Search and select | No | Existing sample reference. Search also matches its lot number |
| Reason for opening | `AuditEvent.reason` | Text up to 2,000 characters | Yes | Why you are keeping the record |

## Rules and hidden logic

- The server rechecks the method's approved content, effective period, current checklist and your qualification. Refresh the choices if a version changed. A link to an unavailable checklist returns you to Checklists.
- Free-form notes need no method qualification. They cannot record equipment or stock use.
- Opening records your name, time and reason in the audit trail (`worksheet.created`). There is no signature at this point.

## Related pages

- [Worksheets](/worksheets/)
- [Checklists](/worksheets/checklists/)
