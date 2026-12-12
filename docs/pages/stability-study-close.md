---
title: Close study
urls: stability:study_close
views: stability.views.study_close
templates: ops/sign.html
models: stability.Study, core.ElectronicSignature
reviewed: 2026-12-03
summary: Sign the closure of an active stability study as completed or terminated early. Quality users only, and never the person who started the study.
---

## Common tasks
### Close the study
1. Check [[Open pulls]]. Completion needs every pull accepted or missed.
2. Choose the [[Outcome]]: [[Completed: every pull accepted or missed]] or [[Terminated early]].
3. Enter your [[Signing username]], a [[Reason for signing]] and your [[Signature PIN]], then select [[Sign and approve]].
### Set up your signature PIN
1. Select [[Enroll or change your signature PIN]] if you have no PIN yet.
### Leave without signing
1. Select [[Cancel]]. Nothing is signed.
## Good to know
- Closing is refused while any pull's testing is in progress, an isolate awaiting identification or review included. An open test that holds nothing does not stop it and is left as it is.
- Completed is refused while pulls are still scheduled or pulled. Finish them or choose Terminated early.
- A closed study's pulls take no more testing.
- You cannot close a study you started, even with the quality role.

## Purpose

Approve closing a study as completed or terminated, with meaning **approved**.

## Who can use it

- Sign-in required. Role: Quality; other roles receive 403.
- A Quality user who started the study sees "You started this study, so you cannot close it.", for an already closed study "This study is already closed.", and while testing of the study's pulls is in progress "Testing of the study's pulls is in progress; finish it first: …" with each reason; no PIN control is shown (403).
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority, and independence rules (no self-review) still apply.

## Layout

- A signing dialog (a plain card without JavaScript): record identifier and revision, the meaning, key facts, signer, the link **Enroll or change your signature PIN**, the form, **Cancel** and the sign button. Opening the page never signs.
- **Denied**: when you may not sign (for example you authored the record), the card shows the facts and a red "Not permitted" notice with the reason and **Back to record** instead of the signer line, the PIN link and the form; the page answers 403 and nothing is signed.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and approve** | Not denied | Role: Quality | Signs with meaning **approved**; returns to the study record with "Study closed." |
| **Cancel** / Escape | Always | Any | Returns to the record; nothing is signed |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Lot / Protocol / Open pulls | — | Display | — | Context for the decision |
| Outcome | `Study.state` | Choice: "Completed: every pull accepted or missed" or "Terminated early" | Yes | Becomes the study's state |
| Signing username | — | Text | Yes | Must equal your own username |
| Reason for signing | `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the signature |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature; never shown again |
| Expected revision (hidden) | `Study.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Preconditions**: still active ("This study is already closed."); you did not start it ("The person who started a study cannot close it."); completion with open pulls is refused ("N pull(s) are not accepted or missed; terminate instead or finish them.").
- **Testing in progress** blocks closing, as completed or terminated, with "Testing of the study's pulls is in progress; finish it first: …" (also checked when signing). Reasons: a test of one of its pulls awaits independent review ("<test> <code> awaits independent review."); an open test already holds an observation, plates or a raw-data file ("<test> <code> holds results or raw data that were not submitted."); or an investigation of one of its tests is open ("<investigation> is open: <trigger>."); or an isolate picked from one has no identification ("LI-n from <test> awaits identification.") or no reviewed one ("The identification of LI-n from <test> awaits independent review."). An open test that holds nothing does not stop closing and is left as it is, also when it has a place in a QC batch; rejecting that batch later leaves it as it is.
- Meaning text adds: a closed study's pulls take no more testing, and open tests that hold nothing are left as they are.
- A closed study and its pulls are immutable. Closing sets the state and the closed time.
- Open pulls means Scheduled or Pulled pulls; the page shows their count. Accepted and Missed pulls do not count.
- **Identity, session and PIN**: you must type your own username and re-enter your signature PIN for every signature; a wrong username, wrong PIN, expired session or locked PIN is refused with an inline message and nothing changes. Failed PIN attempts are counted and audited even though the action is rejected (five failures lock the PIN for 15 minutes).
- **Stale page**: if the record changed after the page opened: "Record changed. Reload and review before signing."
- **Effect**: one transaction applies the change, raises the record revision by 1, writes the audit event `signed.<meaning>` and an immutable signature bound to the new revision.

## Related pages

- Study record (Cancel and success)
