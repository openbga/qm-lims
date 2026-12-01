---
title: New periodic review
urls: validation:review_new
views: validation.review_views.review_new
templates: catalog/form.html
models: validation.PeriodicReview, core.AuditEvent
reviewed: 2026-12-01
summary: Open a periodic review of access, the audit trail or the system for a period that has ended. You become its reviewer. Quality and auditor only, and not if you took part in what it covers.
---

## Common tasks

### Open a review

1. Choose [[Review of]] and enter the [[Procedure]] the laboratory follows.
2. Enter the [[First day]] and [[Last day]] of the period. The last day is before today.
3. For an audit trail review, set [[Events drawn at random]].
4. Select [[Open review]].

### Leave without opening

1. Select [[Cancel]] to return to the list.

## Good to know

- You become the reviewer. Only you record its decisions and findings and conclude it.
- You cannot open a review of what you took part in: the exceptions it lists or, for access, changes you made to other people's accounts.
- Only one review of each kind can be open. Conclude or cancel the open one first.
- An audit trail review draws its random events now, from events that are not yours, and keeps them.

## Purpose

Opens a periodic review of a finished period. The system then gathers the evidence for that kind of review; the reviewer works through it and concludes with a signature.

## Who can use it

- Sign-in required. **quality** and **auditor** only; others, including admin alone, receive 403.
- Refusals appear as a form error and keep your entries.

## Layout

- Breadcrumbs (Validation, Periodic reviews, New periodic review), title "New periodic review", an introduction, the form in groups **Review**, **Period** and **Audit trail sample**, a note "Opening the review is recorded in the audit trail.", **Cancel** and **Open review**. In the shared dialog for quality and auditor.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Open review** | Always | Quality, auditor | Opens the review, message "PR-n opened. You are its reviewer.", and shows it |
| **Cancel** | Always | Quality, auditor | Returns to the list; nothing is opened |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Review of | `PeriodicReview.kind` | Access, Audit trail, System | Yes | What the review covers |
| Procedure | `PeriodicReview.procedure_ref` | Text, max 200 | Yes | The laboratory's procedure for this review, with its revision |
| First day | `PeriodicReview.period_start` | Date | Yes | First day of the period |
| Last day | `PeriodicReview.period_end` | Date | Yes | Last day of the period; before today |
| Events drawn at random | `PeriodicReview.sample_size` | Whole number 0 to 50, default 10 | No | Audit trail review only: how many events of the period, none of them yours, are drawn and kept. Ignored for the other kinds |

## Rules and hidden logic

- **Period**: whole days in the deployment's time zone. "The period ends on or after its first day.", "Review a period that has ended: its last day is before today.", "A period is at most 1100 days long."
- **One open review per kind**: "PR-n, a <kind> review, is still open. Conclude or cancel it before opening another." The database allows one open review of each kind, so two people cannot open the same kind together.
- **Independence**: an audit trail review counts your events in its exception lists (refused signatures and sign-in controls excepted); an access review counts your changes to other people's accounts from the period's first day until now, since its decisions are on the access people hold now. If you acted in any: "You acted in N of <what>. The review is performed by someone who took no part in what it covers: another quality person or an auditor." A system review has no such check.
- **Sample**: drawn at random when the review is opened from the period's events that are not yours, at most the number asked for (fewer if the period has fewer). It is kept with the review.
- **Audit**: audit event `periodic_review.opened` with the reason "<Kind> review of <first day> to <last day>".
- **Database guards**: a review is created open with no outcome, summary or evidence.

## Related pages

- [Periodic reviews](/validation/reviews/)
- Periodic review record (opened afterwards)
