---
title: Checklists
urls: worksheets:checklists
views: worksheets.views.checklist_list
templates: ops/list.html
models: worksheets.Checklist, catalog.MethodRevision, catalog.Method
reviewed: 2026-12-14
summary: Find the steps approved for a method version and earlier versions. An analyst or quality person can write a new checklist.
---

## Common tasks

### Check which steps are approved

1. Enter the method code or document reference in [[Search]] and select [[Apply]].
2. Find the row marked [[Approved]] and open its checklist number.

### Prepare a replacement

1. Select [[New checklist]].
2. Choose the same [[Method version]] and enter the complete new sequence.

## Good to know

- A new draft leaves the current version in force.
- An independent quality person must approve the draft. A later approved version supersedes earlier checklists for that method version.
- A retired method takes no more guided work. Earlier records keep their original checklist.

## Purpose

Find the site checklists for guided worksheets and distinguish drafts, current versions and past versions.

## Who can use it

Sign in as an analyst, reviewer, quality person, auditor or administrator. Only analysts and quality see **New checklist**. Others receive 403 on the form. Accounts without a laboratory role receive 403 here.

## Layout

The tabs open **Worksheets**, **Planned entries** and **Checklists**. A search box, table and footer follow. “No records yet” indicates an empty register. “Nothing matches these filters” indicates a search with no matches.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Planned entries | Always | Any reader | Opens the dated plans on free-form worksheets |
| Worksheets | Always | Any reader | Opens the worksheet list |
| New checklist | Analyst or quality role | Analyst, quality | Opens the form for a first or later checklist |
| Apply, Clear all | Always, or while filtering | Any reader | Applies or clears the search |
| Checklist number | Each row | Any reader | Opens all steps, approval and history |
| Method, Created, Show, Rows per page, pager | When available | Any reader | Sorts by method code or creation time, chooses columns or changes pages |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text up to 100 characters | No | Exact CL-number or partial method code, method title or document reference, ignoring case |
| Checklist | `Checklist.pk`, `version` | Link and integer | — | Record number and version for this method version |
| Method | `Checklist.method`, `MethodRevision.document_ref` | Text | — | Method code and version, document reference |
| Steps | `steps` | Count | — | Number of labels |
| Created by, Created | `created_by`, `created_at` | Person and server time | — | Author and creation time |
| Status | `approved_at`, `version`, `method` | Text | — | Draft, Approved, Superseded or Method retired |

## Rules and hidden logic

- Newest first by default. An invalid search shows an error and leaves the register unfiltered.
- A higher approved version for the same method version gives **Superseded** precedence over other statuses. Otherwise **Method retired** means the method version is out of force.
- Reading adds no signature or audit event.

## Related pages

- [Worksheets](/worksheets/)
- [Planned entries](/worksheets/plans/)
- [Methods](/catalog/methods/)
