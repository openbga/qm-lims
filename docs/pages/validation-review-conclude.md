---
title: Conclude periodic review
urls: validation:review_conclude
views: validation.review_views.review_conclude
templates: ops/sign.html
models: validation.PeriodicReview, validation.ReviewFinding, validation.AccessDecision, core.ElectronicSignature, core.AuditEvent, core.PINCredential
reviewed: 2026-12-01
summary: Sign the conclusion of a periodic review with its outcome and the date the next one falls due. Only the reviewer can. The signature freezes the evidence with its SHA-256.
---

## Common tasks

### Conclude the review

1. Read the facts: findings, open actions and the evidence checksum.
2. Choose the [[Outcome]], write the [[Summary]] and set [[Next review due]]. A system review also lists [[Quality system records considered]].
3. Enter your [[Signing username]], a [[Reason for signing]] and your [[Signature PIN]], then select [[Sign and conclude]].

### Find out why you cannot conclude

1. If [[Not permitted]] shows, read the reason and select [[Back to record]].

## Good to know

- Only the reviewer concludes, and not if they acted in what the review covers.
- An access review needs a current decision on every active account.
- If the evidence changed after you opened this page, signing is refused. Reload and review what changed.
- Five wrong PINs in a row lock your PIN for 15 minutes. Failed attempts are recorded.

## Purpose

Signs the conclusion of an open periodic review with meaning **concluded**, freezing the evidence gathered at that moment.

## Who can use it

- Sign-in required. **quality** and **auditor** only; others, including admin alone, receive 403.
- Only the reviewer who opened the review. Refused with a reason, no PIN control and status 403: "<PR-n> is <state>; nothing more is recorded.", "Only the reviewer who opened this review concludes it.", the involvement refusal ("You acted in N of the exceptions this review lists." or "... the changes to other people's accounts in this period." followed by "The review is performed by someone who took no part in what it covers: another quality person or an auditor.") or, for an access review, "N active account(s) without a current decision: names."

## Layout

- Title "Conclude PR-n". Breadcrumbs (Validation, Periodic reviews, PR-n, Conclude), then a signing dialog (a plain card without JavaScript): the review and revision, what the signature means, the facts, the signer, the link "Enroll or change your signature PIN", the form, **Cancel** and **Sign and conclude**. Opening the page never signs.
- **Facts**: Review, Period, Procedure, Findings (not counting withdrawn), Open actions, Evidence checksum (first 16 characters of the SHA-256).
- **Denied**: a red "Not permitted" notice with the reason and **Back to record**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and conclude** | Not denied | Reviewer | Signs; message "PR-n concluded."; returns to the review |
| **Cancel** | Not denied | Reviewer | Returns; nothing is signed |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Outcome | `PeriodicReview.outcome` | Choice | Yes | No findings; Findings, with the actions recorded; and for a system review only Changes or re-validation needed |
| Summary | `PeriodicReview.summary` | Text, max 4000 | Yes | What the review covered and found |
| Quality system records considered | `PeriodicReview.quality_records` | Text, max 4000 | System review only, then yes | Incidents, deviations, changes and corrective actions considered with their references, or a statement that there were none |
| Next review due | `PeriodicReview.next_due` | Date | Yes | When the next review of this kind falls due; after today |
| Signing username | — | Text | Yes | Must equal your own username |
| Reason for signing | audit reason | Text, max 2000 | Yes | Recorded with the signature |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature |
| Expected revision (hidden) | `PeriodicReview.revision` | Integer | Yes | Revision shown when the page opened |
| Evidence token (hidden) | — | Checksum | Yes | Fingerprint of what you decided on, taken when the page opened |

## Rules and hidden logic

- Meaning text: "You conclude this review with the outcome you choose. Your signature freezes the evidence gathered now, with its SHA-256, the decisions and the findings."
- **Checks at signing** (under a lock on the review): it is open; you are its reviewer and took no part in what it covers; the outcome matches the findings (not withdrawn ones). "Choose the outcome."; "Only a system review concludes that changes or re-validation are needed."; "The review has N finding(s): conclude it with findings, or withdraw a finding recorded in error."; "Record the findings before concluding that there are findings."; "Summarize what the review found."; for a system review "List the incidents, deviations, changes and corrective actions considered, or state that there were none."; "The next review falls due after today."; for an access review every active account has a current decision.
- **Token check**: "The evidence changed since this page was opened. Reload it and review what changed before signing." The last sign-in times and the gathering time do not count as changes.
- **Stale revision**: "Record changed. Reload and review before signing."
- **Effect**: one transaction stores the outcome, summary, quality records and next due date, freezes the evidence (format `oq.periodic-review/1`: the kind's evidence and the findings) with its SHA-256 and the conclusion time, sets the state to Concluded, raises the revision, and writes audit event `signed.concluded` and an immutable signature bound to the new revision.
- **Afterwards**: the Reminders page uses the next due date. Open findings stay open and are closed one by one with a signature.
- **PIN and session**: the usual refusals (no PIN, wrong PIN, lock, different username, expired session); failed attempts are audited though the conclusion is refused.
- **Database guards**: once concluded the review and its content cannot change; the frozen evidence must be present with a 64-character checksum.

## Related pages

- Periodic review record
- Close finding
- [Signature PIN](/signature-pin/)
- [Reminders](/planning/reminders/)
