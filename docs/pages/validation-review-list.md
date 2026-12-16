---
title: Periodic reviews
urls: validation:review_list
views: validation.review_views.review_list
templates: ops/list.html
models: validation.PeriodicReview, validation.ReviewFinding
reviewed: 2026-12-14
summary: The laboratory's periodic reviews of access, the audit trail and the system, with their status and open actions. Quality and auditor open reviews; quality, auditor and admin read them.
---

## Common tasks

### Find a review

1. Type words from the procedure or the summary in [[Search]].
2. Choose a [[Status]] or [[Review of]] and select [[Apply]].
3. Select a review number to open it.

### Open a review of a period that has ended

1. Select [[New periodic review]]. It shows only to quality and auditor.
2. Fill in the form and select [[Open review]] on that page. You become the reviewer.

### Check what is still open

1. Read the [[Status]] and [[Open actions]] columns: a concluded review lists how many of its actions are still open.

## Good to know

- Only the quality, auditor and admin roles can read periodic reviews; the Periodic reviews tab is hidden from everyone else.
- Admin alone can read but not open or conclude a review.
- Only one review of each kind (access, audit trail, system) can be open at a time.
- A review stays in the record when cancelled or concluded. Nothing is deleted.

## Purpose

Lists the periodic reviews of the people's access, of the audit trail and of the system. A review supports the laboratory's own procedure: the system gathers evidence for a period, the reviewer records decisions and findings, and a signature concludes it.

## Who can use it

- Sign-in required. Roles allowed to view: **quality**, **auditor**, **admin**. Others receive 403.
- **New periodic review** is shown to **quality** and **auditor** only.

## Layout

- Section tabs **Intended use**, **Rehearsals**, **Periodic reviews** and **Findings** (the last two tabs are shown to quality, auditor and admin), title "Periodic reviews" and an introduction.
- A filter bar: **Search**, **Status**, **Review of**, **Apply**, and **Clear all** once a filter is set.
- A table with the columns **Review** (PR-n, with its procedure under it), **Review of**, **Period** (sortable), **Reviewer**, **Status**, **Next due** (sortable), **Open actions**; paging as on other lists.
- Empty state: "Open a review once its period has ended. A quality person or an auditor who took no part in what it covers performs it."

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New periodic review** | Always for quality and auditor | Quality, auditor | Opens the form for a new review |
| Review number (PR-n) | Every row | Any viewer | Opens the review |
| Column headings **Period**, **Next due** | Always | Any viewer | Sort the whole list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | `PeriodicReview.procedure_ref`, `.summary` | Text, max 100 | No | Case-insensitive match in the procedure or the conclusion summary |
| Status | `PeriodicReview.state` | Choice | No | **All**, **Open**, **Concluded**, **Cancelled** |
| Review of | `PeriodicReview.kind` | Choice | No | **All**, **Access**, **Audit trail**, **System** |
| Review | `PeriodicReview.pk`, `.procedure_ref` | PR-n | — | Link to the review, with its procedure |
| Period | `period_start`, `period_end` | Dates | — | The days the review covers |
| Reviewer | `PeriodicReview.reviewer` | Person | — | Who opened the review and performs it |
| Status (column) | — | Status | — | "Open"; "Cancelled"; for a concluded review "Concluded", "Concluded: N action(s) open" or "Concluded: re-validation needed" |
| Next due | `PeriodicReview.next_due` | Date | — | When the next review of this kind falls due, set at conclusion |
| Open actions | `ReviewFinding.state` | Count | — | Findings of the review still open |

## Rules and hidden logic

- The count in **Open actions** uses the laboratory’s number format. The same count appears in **Status** when a concluded review still has actions open and does not require re-validation.
- The review period and next due date use the laboratory’s date format. Sorting by either column orders the actual dates.
- **Order**: newest opened first by default.
- **Permissions**: the view requires quality, auditor or admin.
- **Status wording**: a re-validation outcome shows "Concluded: re-validation needed" whatever the open actions.

## Related pages

- Periodic review record (select a number)
- New periodic review
- [Intended use](/validation/) and [Rehearsals](/validation/rehearsals/)
- [Reminders](/planning/reminders/)
