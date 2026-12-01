---
title: Cancel periodic review
urls: validation:review_cancel
views: validation.review_views.review_cancel
templates: catalog/form.html
models: validation.PeriodicReview, core.AuditEvent
reviewed: 2026-12-01
summary: Cancel an open periodic review that will not be concluded, for example one opened for the wrong period. It stays in the record. Refused while findings are open.
---

## Common tasks

### Cancel the review

1. Give the [[Reason for cancelling]].
2. Select [[Cancel review]]. You return to the review, which shows as Cancelled.

### Leave without cancelling

1. Select [[Cancel]] to return to the review. Nothing changes.

## Good to know

- The reviewer or a quality person can cancel, only while the review is open.
- Close or withdraw every open finding first; otherwise the page returns to the review with a warning.
- A cancelled review stays in the record. Open a new review to do it again.
- The cancellation is not signed; the history keeps your reason.

## Purpose

Ends an open review that will not be concluded, and frees its kind for a new review.

## Who can use it

- Sign-in required. **quality** and **auditor** only; others receive 403.
- The review's reviewer, or a quality person who took no part in what the review covers. Otherwise you return to the review with a warning: "Only the reviewer or a quality person cancels a periodic review.", the involvement refusal ("You acted in N of ..."), "Close or withdraw the review's open findings before cancelling it." or "<PR-n> is <state>; nothing more is recorded."

## Layout

- Breadcrumbs (Validation, Periodic reviews, PR-n, Cancel review), title "Cancel review PR-n", an introduction, the form, **Cancel** and **Cancel review** (red). Opens in the shared dialog.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Cancel review** | Always on this page | Reviewer or quality | Cancels it; message "PR-n cancelled."; returns to the review |
| **Cancel** | Always | Reviewer or quality | Returns to the review |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason for cancelling | `AuditEvent.reason` | Text, max 2000 | Yes | Why it is cancelled |
| Expected revision (hidden) | `PeriodicReview.revision` | Integer | Yes | Stale: "The review changed. Reload before cancelling it." |

## Rules and hidden logic

- **Effect**: sets the state to Cancelled with the time, raises the revision, and writes audit event `periodic_review.cancelled` with your reason. The review then holds no outcome, summary or evidence.
- **Database guards**: only an open review can be cancelled, once; its content never changes.
- **Reminders**: open findings of a cancelled review are not reminded. A cancelled review is not the "latest concluded" one.

## Related pages

- Periodic review record
- [Periodic reviews](/validation/reviews/)
