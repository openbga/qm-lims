---
title: New worksheet
urls: worksheets:new
views: worksheets.views.new_worksheet
templates: catalog/form.html
models: analytical.AnalyticalTest, analytical.QCBatch, worksheets.Worksheet, worksheets.Checklist, catalog.MethodRevision, quality.Sample, laboratory.Qualification, core.AuditEvent
reviewed: 2026-12-14
summary: Open a worksheet for your own notes or follow a site checklist. You can name a lot sample so the notes appear on the lot record.
---

## Common tasks

### Start development notes or record a plan

1. Give the record a [[Title]]. Leave [[Worksheet format]] at [[Free-form notes]].
2. Enter a [[Reason for opening]] and select [[Open worksheet]].

### Start guided work

1. Check the method version and checklist version under [[Worksheet format]].
2. Enter a [[Title]]. If the notes concern a sample, find it by reference or lot number under [[Lot sample]].
3. Enter a [[Reason for opening]] and select [[Open worksheet]].

### Start from an assigned test

1. On the test in [[Testing]], choose [[Open guided worksheet]].
2. Check [[Linked test]], [[Lot and sample]], [[Checklist]], [[Reading in Testing]] and [[Batch QC]]. If you see [[Preparation only]], read the reason.
3. Enter a [[Title]] and [[Reason for opening]]. Select [[Open worksheet]].

## Good to know

- Starting on a test fixes the sample, test and checklist. Missing or incomplete batch QC allows preparatory notes only.
- The title, format, method version and sample stay fixed. If one is wrong, cancel the worksheet with a reason and open another.
- Naming a sample includes all notes, plans and references in the lot and its export. It records no sample use.
- Analysts, reviewers, quality staff, auditors and administrators can read the notes. Leave out personal and restricted information.
- Guided work needs a current qualification to perform the method. Neither format provides an analytical result.

## Purpose

Open a supporting record for one analyst. Leave out personal details, credentials and other sensitive information.

## Who can use it

Sign in as an analyst. Other roles have no action and receive 403.

## Layout

The four fields are followed by **Cancel** and **Open worksheet**. Opening from a checklist selects it for you. Opening on a test shows fixed references above the title and reason instead of format and sample choices.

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
| Linked test, Batch QC, Preparation only | `Worksheet.test`, `AnalyticalTest.batch` | References and text | — | Test number, code and revision, batch status and any reason work is limited to preparation |
| Lot and sample, Checklist | `Worksheet.sample`, `checklist` | Fixed references, hidden IDs | When linked | The linked test supplies its sample. The current approved checklist supplies the steps |
| Reading in Testing | `Checklist.allow_reading` | Text | — | Whether this version allows the original analyst to enter one manual number in Testing after independent review of a linked worksheet |
| Evidence check (hidden) | — | Text | When linked | Identifies the evidence shown. Reload and check any changes before saving |
| Reason for opening | `AuditEvent.reason` | Text up to 2,000 characters | Yes | Why you are keeping the record |

## Rules and hidden logic

- A test link requires one open in-house test on an assigned lot sample in quarantine. Its requirement and approved method version must match the lot assignment and the checklist. Only the test record offers this link. A worksheet cannot gain or switch tests later.
- Pulls, reassessments, supplier substitutions and contract reports are excluded. A closed or mismatched batch, failed QC or another testing restriction can prevent opening. If a check changes, return to the test and check again.
- The server rejects conflicting test, sample or checklist references, including a test posted on an ordinary worksheet. Linked worksheets also appear on the test record.
- The server rechecks the method's approved content, effective period, current checklist and your qualification. Refresh the choices if a version changed. A link to an unavailable checklist returns you to Checklists.
- A free-form note can include a planned date and a plan reference, or cite an existing structure or archive record by ID, revision and register. A cited entry can include a checksum and, for a structure, one line of notation with its format. The site keeps the original.
- Free-form notes need no method qualification. They cannot record equipment or stock use.
- Only worksheets opened from Testing can link to a later observation. If the checklist allows it, the same analyst may record one direct number after independent worksheet review. Report all resource use on the steps. Any such use rules out the linked reading.
- Opening records your name, time and reason in the audit trail (`worksheet.created`). There is no signature at this point.

## Related pages

- [Testing](/testing/) and the test record.
- [Worksheets](/worksheets/)
- [Checklists](/worksheets/checklists/)
