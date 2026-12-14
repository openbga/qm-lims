---
title: Findings
urls: validation:finding_list
views: validation.review_views.finding_list
templates: ops/list.html
models: validation.ReviewFinding, validation.PeriodicReview
reviewed: 2026-12-14
summary: Find periodic-review findings across the laboratory, filter by status and open their reviews for follow-up.
---

## Common tasks

### Find overdue work

1. Select [[Findings]] in Validation, or [[Overdue findings]] on the Auditor dashboard.
2. On the list, set [[Status]] to [[Overdue]] and apply the filter if it is not already selected.
3. Select the finding number to open its review at the [[Findings]] section.

### Find a quality system reference

1. Enter the reference in [[Search]] and apply the filters.
2. Select a finding number to open its review.

## Good to know

- [[Due]] uses the laboratory’s date format here and in the review. [[Recorded]] includes the time and time zone, as on the Auditor dashboard.
- An open finding is overdue from the day after its due date.
- Open findings can belong to reviews that are already concluded.
- Findings with no due date appear under [[Open]] regardless of their age.
- Long text in What was found and Action shows two lines. Point at it for the full text, or open the review.

## Purpose

Look up recorded findings across periodic reviews and reach the review that holds each finding's evidence and follow-up.

## Who can use it

Sign-in and the quality, auditor or admin role are required. Other signed-in accounts receive 403 at the address and have no Findings tab. The review page applies its own rules to follow-up actions.

## Layout

The Validation tabs are **Intended use**, **Rehearsals**, **Periodic reviews** and **Findings**. The list has a search box, a **Status** filter, sortable **Recorded** and **Due** columns, column choices and paging at 25, 50 or 100 rows. The default order is earliest recorded first. **What was found** and **Action** wrap and end in an ellipsis after two lines. When the table is too wide for its panel, **Action** and **Quality system reference** are hidden first, then **What was found**; **Columns** shows them again. On a phone the Validation tabs scroll sideways in their row, with the current tab in view. If no records match the filters, the list offers to clear them.

## Actions

| Action | Result |
|---|---|
| Apply | Applies the search and status filter. |
| Clear all | Resets the filters. |
| Columns | Chooses which list columns to show or hide and their order. |
| Select a finding number | Opens the Findings section of that finding's periodic review. |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | `ReviewFinding.description`, `ReviewFinding.action`, `ReviewFinding.quality_reference` | Text, max 100 characters | No | Matches text in what was found, the action or the quality system reference. |
| Status filter | `ReviewFinding.state`, `ReviewFinding.due_on` | Choice | No | All, Open, Closed, Withdrawn or Overdue. |
| Finding | `ReviewFinding.review`, `ReviewFinding.number` | Identifier | — | Review number followed by the finding number within it. |
| Status | `ReviewFinding.state`, `ReviewFinding.due_on` | Status | — | Open, Open: overdue, Closed or Withdrawn. |
| What was found | `ReviewFinding.description` | Text | — | Observation recorded in the periodic review. |
| Action | `ReviewFinding.action` | Text | — | Work needed to follow up the finding. |
| Due | `ReviewFinding.due_on` | Date | — | Optional due date. |
| Recorded | `ReviewFinding.recorded_at` | Local date and time | — | Time the finding was recorded. |
| Quality system reference | `ReviewFinding.quality_reference` | Text | — | Reference to the follow-up record, when stated. |

## Rules and hidden logic

Overdue includes only open findings with a due date before the laboratory's local date. Findings without a due date remain in Open. The Auditor dashboard uses these same Open and Overdue filters. The list reads the records. Closures and withdrawals are available from the review according to its permissions.

## Related pages

- [Periodic reviews](/validation/reviews/)
- [Auditor dashboard](/dashboard/auditor/)
