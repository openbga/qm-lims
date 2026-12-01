---
title: Close review finding
urls: validation:finding_close
views: validation.review_views.finding_close
templates: ops/sign.html
models: validation.ReviewFinding, validation.PeriodicReview, core.ElectronicSignature, core.AuditEvent, core.PINCredential
reviewed: 2026-12-01
summary: Sign that the action of a periodic review finding is done, and say what was done. Any quality person or auditor can, before or after the review is concluded.
---

## Common tasks

### Close the finding

1. Describe [[What was done]].
2. Enter your [[Signing username]], a [[Reason for signing]] and your [[Signature PIN]], then select [[Sign and close]].

### Find out why you cannot close it

1. If [[Not permitted]] shows, read the reason and select [[Back to record]].

## Good to know

- Any quality person or auditor can close a finding, not only the reviewer, and also after the review is concluded.
- Closing needs a signature and your PIN each time.
- A finding of a cancelled review cannot be closed; a withdrawn or closed finding cannot be closed again.
- Five wrong PINs in a row lock your PIN for 15 minutes. Failed attempts are recorded.

## Purpose

Signs the closure of one finding with meaning **closed**.

## Who can use it

- Sign-in required. **quality** and **auditor** only; others, including admin alone, receive 403.
- Refused with a reason, no PIN control and status 403: "Finding PR-n/m is <state>.", "PR-n was cancelled.", "Only a quality person or an auditor closes a finding." or "A finding about your own account is closed by someone else."

## Layout

- Title "Close finding PR-n/m". Breadcrumbs (Validation, Periodic reviews, PR-n, Close finding m), then a signing dialog: the finding and revision, what the signature means, the facts (Finding, What was found, Action, Quality system reference, Due, Recorded), the signer, the form, **Cancel** and **Sign and close**. Opening the page never signs.
- **Denied**: a red "Not permitted" notice with the reason and **Back to record**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and close** | Not denied | Quality, auditor | Signs; message "Finding PR-n/m closed."; returns to the review |
| **Cancel** | Not denied | Quality, auditor | Returns; nothing is signed |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| What was done | `ReviewFinding.closure` | Text, max 4000 | Yes | The action taken and where it is recorded. "Say what was done." if empty |
| Signing username | — | Text | Yes | Must equal your own username |
| Reason for signing | audit reason | Text, max 2000 | Yes | Recorded with the signature |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature |
| Expected revision (hidden) | `ReviewFinding.revision` | Integer | Yes | Stale: "Record changed. Reload and review before signing." |

## Rules and hidden logic

- Meaning text: "You sign that the action of this finding is done, as you describe."
- **Effect**: sets the finding to Closed with the closure text and the signing time, raises its revision, and writes audit event `signed.closed` and an immutable signature. The review's frozen evidence is not changed; the review's status counts one open action fewer.
- **Not enforced by this page**: the closer need not differ from the reviewer or the person who recorded the finding.
- **PIN and session**: the usual refusals; failed attempts are audited though the closure is refused.
- **Database guards**: a finding is closed once and its recorded content never changes.

## Related pages

- Periodic review record
- [Signature PIN](/signature-pin/)
