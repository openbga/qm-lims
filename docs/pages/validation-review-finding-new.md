---
title: Record review finding
urls: validation:review_finding_new
views: validation.review_views.review_finding_new
templates: catalog/form.html
models: validation.ReviewFinding, validation.PeriodicReview, core.AuditEvent
reviewed: 2026-12-01
summary: Record what an open periodic review found and the action to take. Only the reviewer records findings. The finding is followed up in the quality system and closed with a signature.
---

## Common tasks

### Record a finding

1. Describe [[What was found]] and the [[Action]].
2. Add the [[Quality system reference]] and a [[Due]] date if you have them.
3. Select [[Record finding]].

### Leave without recording

1. Select [[Cancel]] to return to the review.

## Good to know

- Only the reviewer records findings, and only while the review is open.
- A finding is never edited. One recorded in error is withdrawn, with a reason, while the review is open.
- To conclude with "No findings" the review must have no finding that is open or closed; withdraw those recorded in error.
- Findings are closed later with a signature, even after the review is concluded.

## Purpose

Adds a numbered finding to an open periodic review.

## Who can use it

- Sign-in required. **quality** and **auditor** only; others receive 403.
- Only the review's reviewer, while they took no part in what it covers. Anyone else, and any state other than open, returns to the review with a warning ("Only the reviewer who opened this review records its decisions and findings.", "<PR-n> is concluded; nothing more is recorded.", or the involvement refusal "You acted in N of ...").

## Layout

- Breadcrumbs (Validation, Periodic reviews, PR-n, Record finding), title "Record finding · PR-n", an introduction, the form in groups **Finding** and **Follow-up**, a note "The finding is recorded in the audit trail.", **Cancel** and **Record finding**. Opens in the shared dialog.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record finding** | Always on this page | Reviewer | Records it; message "Finding PR-n/m recorded."; returns to the review |
| **Cancel** | Always | Reviewer | Returns to the review |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| What was found | `ReviewFinding.description` | Text, max 4000 | Yes | What the review found, with the records or events it concerns |
| Action | `ReviewFinding.action` | Text, max 2000 | Yes | What is to be done, and by whom |
| Quality system reference | `ReviewFinding.quality_reference` | Text, max 200 | No | The deviation, corrective action, change or incident record that follows it up |
| Due | `ReviewFinding.due_on` | Date | No | When the action is to be done; today or later. Feeds the Reminders page |
| Expected revision (hidden) | `PeriodicReview.revision` | Integer | Yes | The revision when the page opened |

## Rules and hidden logic

- **Validations**: "State what was found and the action to take."; "The action falls due today or later."; stale: "The review changed. Reload it before recording the finding."
- **Effect**: adds the finding as number n+1, state Open, raises the review revision, and writes audit event `periodic_review.finding_recorded`. The finding is not signed.
- **Database guards**: a finding is created open and only while its review is open.

## Related pages

- Periodic review record
- Close finding, Withdraw finding
- [Reminders](/planning/reminders/)
