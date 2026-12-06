---
title: Withdraw review finding
urls: validation:finding_withdraw
views: validation.review_views.finding_withdraw
templates: catalog/form.html
models: validation.ReviewFinding, validation.PeriodicReview, core.AuditEvent
reviewed: 2026-12-06
summary: Withdraw a finding recorded in error while its review is open. It stays in the record and no longer counts. Only the person who recorded it can.
---

## Common tasks

### Withdraw the finding

1. Give the [[Reason for withdrawing]].
2. Select [[Withdraw finding]]. You return to the review, which shows the finding as Withdrawn.

### Leave without withdrawing

1. Select [[Cancel]] to return to the review.

## Good to know

- Only the person who recorded the finding, only while the review is open, and only for an open finding.
- A withdrawn finding keeps its content in the record and does not count when concluding.
- A finding whose action was done is closed with a signature instead.
- The withdrawal is not signed; the history keeps your reason.

## Purpose

Removes a finding recorded in error from the review's findings, without deleting it.

## Who can use it

- Sign-in required. **quality** and **auditor** only; others receive 403.
- Only the person who recorded the finding, while the review and the finding are open, and never a finding about your own account (a change needed on the reviewer's account is recorded, and withdrawn, by another quality person or auditor). Otherwise you return to the review with a warning: "Finding PR-n/m is <state>.", "<PR-n> is <state>; nothing more is recorded.", "A finding about your own account is not yours to withdraw." or "Only the person who recorded a finding withdraws it."

## Layout

- Breadcrumbs (Validation, Periodic reviews, PR-n, Withdraw finding m), title "Withdraw finding PR-n/m", an introduction, facts (Finding, What was found, Action, Quality system reference, Due, Recorded), the form, **Cancel** and **Withdraw finding** (red). Opens in the shared dialog.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Withdraw finding** | Always on this page | Its recorder | Withdraws it; message "Finding PR-n/m withdrawn."; returns to the review |
| **Cancel** | Always | Its recorder | Returns to the review |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason for withdrawing | `AuditEvent.reason` | Text, max 2000 | Yes | Why it is withdrawn |
| Expected revision (hidden) | `ReviewFinding.revision` | Integer | Yes | Stale: "The finding changed. Reload before withdrawing it." |

## Rules and hidden logic

- **Effect**: sets the finding to Withdrawn with the time, raises its revision and the review's revision, and writes audit event `periodic_review.finding_withdrawn` with your reason. A decision whose change-needed finding is withdrawn is no longer current: the account needs a decision again.
- **Access review**: the decision that created the finding stays as recorded.
- **Database guards**: a finding is withdrawn once, only while its review is open; its content never changes.

## Related pages

- Periodic review record
- Record finding
