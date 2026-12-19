---
title: Record access decision
urls: validation:review_decide
views: validation.review_views.review_decide
templates: catalog/form.html
models: validation.AccessDecision, validation.ReviewFinding, validation.PeriodicReview, core.AuditEvent
reviewed: 2026-12-19
summary: Decide, in an access review, whether one account and its roles are still needed. A change needed becomes a finding. Nobody decides on their own account.
---

## Common tasks

### Confirm an account's access

1. Choose [[Access confirmed]] under [[Decision]].
2. Add a [[Note]] if the next reviewer should know something, then select [[Record decision]].

### Record that a change is needed

1. Choose [[Change needed]] and say in [[Note]] what is to change.
2. Describe the [[Action]], and add the [[Quality system reference]] and [[Due]] date if any.
3. Select [[Record decision]]. A finding is created.

## Good to know

- You cannot decide on your own account. Another quality person or an auditor decides on the reviewer's account.
- The decision records the account's roles and state now. If they change afterwards, the decision shows "Out of date" and is made again.
- A decision is not edited: a new one replaces it and the earlier one stays.
- Making the change itself is done under Users and roles, not here.

## Purpose

Records the access review's decision on one account: its access is confirmed, or a change is needed.

## Who can use it

- Sign-in required. **quality** and **auditor** only; others receive 403.
- Only the reviewer decides on accounts other than their own; for the reviewer's own account, any other quality person or auditor decides. Either must have changed no one else's account since the period began (otherwise: "You acted in N of the changes to other people's accounts since the period began..."). Otherwise you return to the review with a warning: "Decisions on accounts belong to an access review.", "<PR-n> is <state>; nothing more is recorded.", "You cannot decide on your own access: another quality person or auditor does." or "Only the reviewer who opened this review records its decisions and findings."

## Layout

- Breadcrumbs (Validation, Periodic reviews, PR-n, Record decision), title "Record decision · username", an introduction, facts (Account, Roles, State, Last sign-in, Review), the form in groups **Decision** and **Follow-up of a change**, a note "The decision is recorded in the audit trail with the account's roles now.", **Cancel** and **Record decision**. Opens in the shared dialog.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record decision** | Always on this page | As above | Records it; message "Decision on <username> recorded."; returns to the review |
| **Cancel** | Always | As above | Returns to the review |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Decision | `AccessDecision.decision` | Access confirmed, Change needed | Yes | Confirmed: still needed for the person's job. Change needed: a role is to be removed or added, or the account deactivated |
| Note | `AccessDecision.note` | Text, max 2000 | For Change needed | What is to change, or anything for the next reviewer |
| Action | `ReviewFinding.action` | Text, max 2000 | For Change needed | What is to be done and by whom |
| Quality system reference | `ReviewFinding.quality_reference` | Text, max 200 | No | The record that follows it up |
| Due | `ReviewFinding.due_on` | Date | No | When the change is to be done; today or later |
| Expected revision (hidden) | `PeriodicReview.revision` | Integer | Yes | The revision when the page opened |

## Rules and hidden logic

In an additional laboratory, the account must be assigned there. The server checks again when you record the decision. Changing another person’s roles in this lab counts toward your involvement, even when you did it from the original lab.

- **Validations**: "Say what needs to change." (note) and "Say what is to be done about it." (action) for Change needed; "The action falls due today or later."; stale: "The review changed. Reload it before recording the decision."
- **Effect**: one transaction adds the decision with the account's roles and active state, creates a finding for Change needed (described as "<username>: <note>", numbered in the review), raises the review revision, and writes audit event `periodic_review.decision_recorded`.
- **Database guards**: decisions are append-only and only on an open access review; a decision cannot be on its recorder's own account.

## Related pages

- Periodic review record
- Users and roles (to make the change)
