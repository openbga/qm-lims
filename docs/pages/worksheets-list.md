---
title: Worksheets
urls: worksheets:list
views: worksheets.views.worksheet_list
templates: ops/list.html
models: analytical.AnalyticalTest, worksheets.Worksheet, worksheets.Checklist, quality.Sample, quality.Lot, catalog.MethodRevision
reviewed: 2026-12-14
summary: Find a worksheet by its title, number, method, test, sample or lot. Analysts can start free-form notes or a guided record for an approved method.
---

## Common tasks

### Find the work for a lot

1. Enter a lot number or sample reference in [[Search]].
2. Select [[Apply]], then open the worksheet number.

### Find notes for one test

1. Enter its full T-number in [[Search]] and select [[Apply]].
2. Open a worksheet number for its notes or select the [[Test]] number to go to Testing.

### Find submissions to review

1. Choose [[Awaiting review]] under [[Status]] and select [[Apply]].
2. Open a record to read the notes, departures and corrections.

### Begin a record

1. Select [[New worksheet]].
2. Choose a checklist under [[Worksheet format]] or keep [[Free-form notes]].

## Good to know

- A guided worksheet uses the approved checklist for one method version. The [[Checklists]] tab shows the steps.
- To keep notes for a particular test, open its record in [[Testing]] and choose [[Open guided worksheet]].
- Free-form notes can include a planned date and a reference to a site record. Enter results separately in [[Testing]].
- Awaiting review includes your own submissions. You cannot review or return your own work or a linked test’s notes if you contributed test data or batch QC.

## Purpose

Find supplemental work and follow it through submission, return, review or cancellation.

## Who can use it

Sign in as an analyst, reviewer, quality person, auditor or administrator. Only analysts see **New worksheet**. Other roles receive 403 on the creation form. A signed-in account without a laboratory role receives 403 here.

## Layout

The **Worksheets**, **Planned entries** and **Checklists** tabs share a sidebar item. The toolbar filters the table. The footer has column choices, rows per page and paging. A new list shows “No records yet”. A search with no matches shows “Nothing matches these filters”.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| New worksheet | Analyst role | Analyst | Opens the form for either format |
| Planned entries | Always | Any reader | Opens the dated plans on free-form worksheets |
| Checklists | Always | Any reader | Shows checklist versions |
| Apply, Clear all | Always, or with filters | Any reader | Applies or clears the filters |
| Test number | A worksheet names a specific test | Any reader | Opens that test |
| Worksheet number, Lot sample | Each row, sample if named | Any reader | Opens the worksheet or its lot |
| Worksheet, Opened, Show, Rows per page, pager | When available | Any reader | Sorts by title or opening time, chooses columns or pages the full filtered list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, up to 100 characters | No | Exact WS-number or T-number, or partial title, method code, sample reference or lot number, ignoring case |
| Format | `Worksheet.checklist` | Choice | No | All, Guided or Free-form |
| Status | `Worksheet.state` | Choice | No | All, Open, Awaiting review, Returned, Reviewed or Cancelled |
| Worksheet | `Worksheet.pk`, `title` | Link and text | — | Number and title |
| Format, Lot sample | `checklist`, `sample` | Text and link | — | Method and checklist versions for guided work, sample reference and lot number when given |
| Test | `Worksheet.test` | Link | — | The one test named when opening this guided worksheet |
| Analyst, Opened | `created_by`, `created_at` | Person and server time | — | Who opened it and when |
| Status | `state` | Text | — | Where the record stands |

## Rules and hidden logic

- The list opens newest first. Filters combine. A bad filter shows an error and leaves the records unfiltered.
- A sample reference makes the worksheet visible on the lot and in its complete export. It does not record consumption.
- Viewing or filtering adds no signature or audit event.

## Related pages

- [Testing](/testing/) and individual test records.
- [Planned entries](/worksheets/plans/)
- [Checklists](/worksheets/checklists/)
- [Material lots](/lots/)
