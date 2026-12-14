---
title: Planned entries
urls: worksheets:plans
views: worksheets.views.plans
templates: ops/list.html
models: worksheets.Entry, worksheets.Worksheet, quality.Sample, quality.Lot
reviewed: 2026-12-14
summary: Find dated plans in free-form worksheets. Open an entry to read the note and see any earlier versions.
---

## Common tasks

### Check plans for a period

1. Enter the first planned date in [[From]] and the last in [[To]].
2. Choose a worksheet [[Status]] if you want to narrow the list.
3. Select [[Apply]]. Both dates count.

### Find a plan in a notebook

1. Enter a plan reference, worksheet number or site record ID in [[Search]].
2. Select [[Apply]].
3. Select the link under [[Entry]] to read the note and its corrections.

## Good to know

- Each current dated entry has its own row. One worksheet can appear several times.
- A correction can move an entry to another day or remove its date. The worksheet keeps the earlier version.
- [[Status]] describes the whole worksheet. Plans on cancelled worksheets remain visible and show [[Cancelled]].
- A planned date creates no assignment or deadline. Check [[Testing]] separately for results.

## Purpose

Look up planned notebook work and its source. Dates come from entries made by the analyst. A planned date has no effect on the time of a signature or when an entry was recorded.

## Who can use it

Analysts, reviewers, quality staff, auditors and administrators can read this page. Other signed-in users receive 403. The page has no controls for changing a plan.

## Layout

The tabs open Worksheets, Planned entries and Checklists. A toolbar filters the table. With no plans the page shows **No records yet**. If filters exclude every entry it shows **Nothing matches these filters**. The footer offers column choices, rows per page and paging.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Apply, Clear all | Always, or with filters | Any reader | Applies or removes the filters |
| Entry | Each row | Any reader | Opens the exact entry revision on its worksheet |
| Lot sample | A linked sample exists | Any reader | Opens the lot |
| Planned date, Plan reference | Table headings | Any reader | Sorts all matching entries, reversing the order on a second selection |
| Columns, Rows per page, pager | Table or page controls available | Any reader | Chooses visible columns, page size or another page |
| Worksheets, Checklists | Always | Any reader | Opens the other lists |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, up to 120 characters | No | Full WS-number or part of a worksheet title, plan reference, site record ID, register, sample reference or lot number, ignoring case |
| From, To | `Entry.planned_date` | Calendar dates | No | Inclusive bounds. Either or both may be blank |
| Status | `Worksheet.state` | Choice or text | No | All, Open, Awaiting review, Returned, Reviewed or Cancelled |
| Entry | `Worksheet.pk`, `title`, `Entry.number` | Link and text | — | The worksheet and the entry number within it |
| Planned date, Plan reference | `Entry.planned_date`, `plan_reference` | Date and text | — | Current plan details |
| Lot sample | `Worksheet.sample` | Optional link | — | Sample reference with lot number |
| Analyst | `Worksheet.created_by` | Person | — | Who opened the worksheet |

## Rules and hidden logic

- The list uses the laboratory’s date format. Enter dates in the filters as YYYY-MM-DD.
- A free-form entry must have a planned date and no later correction to be listed. Guided entries never appear. Cancelled worksheets remain part of the record.
- The first visit shows the earliest date first. The system remembers the selected sort and page size. Entries with the same sort value appear in record order.
- Filters apply together. A reversed date range or an invalid value shows **These filters cannot be applied**. Correct the filter or clear it to see results.
- Reading or filtering signs nothing and adds no audit event.

## Related pages

- [Worksheets](/worksheets/)
- [Checklists](/worksheets/checklists/)
- [Material lots](/lots/)
