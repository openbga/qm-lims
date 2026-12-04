---
title: Accept pull
urls: stability:pull_accept
views: stability.views.pull_accept
templates: ops/sign.html
models: stability.Pull, stability.StorageExcursion, core.ElectronicSignature
reviewed: 2026-12-04
summary: Sign the independent review of a stability pull and its evidence, and for a pull tested in the system, how its results compare with the acceptance criteria. Reviewers only.
---

## Common tasks
### Accept the pull
1. Check the facts, including [[Evidence]] and, for a pull tested in the system, [[Outcome recorded with your signature]].
2. Enter your [[Signing username]], a [[Reason for signing]] and your [[Signature PIN]].
3. Select [[Sign and review]]. The pull becomes Accepted.
### Set up your signature PIN
1. Select [[Enroll or change your signature PIN]] if you have no PIN yet.
### Leave without signing
1. Select [[Cancel]]. Nothing is signed.
## Good to know
- You cannot accept a pull you took, linked evidence for, produced test data for or recorded an isolate or an identification for, whatever roles you hold.
- Accepting records the outcome, including "Does not meet the acceptance criteria". Accepted is not the same as conforming.
- Acceptance freezes the results with the pull. It does not change the record of the lot.
- While a storage excursion awaiting review affected the pull, the page names it and asks for no PIN. Quality concludes or withdraws the excursion first.
- For a pull tested in the system, signing is refused until testing is complete, isolates included. The page lists what is still open.

## Purpose

Independently review a pull, its evidence (its own tests, a linked sample or external evidence) and the testing outcome, with meaning **reviewed**.

## Who can use it

- Sign-in required. Role: Reviewer.
- Other roles receive 403. A Reviewer who is not permitted sees the reason and no PIN control (403): "You pulled, documented, produced test data or recorded an isolate for this pull, so you cannot accept it." (checked first), "This pull is not awaiting acceptance.", "EXC-n at <code> awaits review: the pull was stored in its chamber." (one for each excursion awaiting review that affected the pull, joined) or,  for a pull tested in the system whose testing is incomplete, "Testing is not complete: …" with each blocker.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority, and independence rules (no self-review) still apply.

## Layout

- Title "Accept pull · <timepoint>". A signing dialog (a plain card without JavaScript): record identifier and revision, the meaning, key facts, signer, the link **Enroll or change your signature PIN**, the form, **Cancel** and the sign button. Opening the page never signs.
- **Denied**: when you may not sign (for example you authored the record), the card shows the facts and a red "Not permitted" notice with the reason and **Back to record** instead of the signer line, the PIN link and the form; the page answers 403 and nothing is signed.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and review** | Not denied | Role: Reviewer | Signs with meaning **reviewed**; returns to the record with a confirmation message |
| **Cancel** / Escape | Always | Any | Returns to the record; nothing is signed |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Required tests / Pulled on / Evidence / Deviation | — | Display (Evidence shows "Tested in the system", the linked sample's reference, or the external sample ID) | — | What you are reviewing |
| Isolates (only when isolates were picked) | — | Display | — | Each isolate with what it was identified as, in words |
| One line per reported result (pull tested in the system) | — | Display | — | Test name and code, then the test label, its result with unit and "against <acceptance criterion>"; green when it conforms, red when not |
| Outcome recorded with your signature | `Pull.outcome` | "Meets the acceptance criteria" or "Does not meet the acceptance criteria" | — | Shown once every test is decided; stored with the acceptance |
| Signing username | — | Text | Yes | Must equal your own username |
| Reason for signing | `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the signature |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature; never shown again |
| Expected revision (hidden) | `Pull.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Preconditions**: pulled and study active ("This pull is not awaiting acceptance."); no storage excursion awaiting review affected the pull (the pull was stored in its chamber during it; "EXC-n at <code> awaits review: the pull was stored in its chamber."); you did not pull it, never linked its evidence (any earlier link counts, even if someone re-linked it since) and, for a linked sample, did not create the sample, record, submit or investigate any of its test data (observations including corrected originals, submission, batch QC, investigation entries) or record an isolate of its tests or an identification of one, whatever other roles you hold ("You cannot accept a pull you pulled, documented, produced test data for or recorded an isolate or an identification of an isolate for.").
- **Tested in the system** (the pull has tests of its own): acceptance needs every test code of the time point decided, no test open or awaiting review, no open investigation and no isolate without a reviewed identification ("Testing is not complete: …" lists the reasons, such as "<code>: no test is assigned.", "<test> awaits independent review.", "LI-n from <test> awaits identification." or "The identification of LI-n from <test> awaits independent review."). A reviewed conforming result counts (if it had an investigation, only when invalidated; and not while a lot it rests on was not fit for use, was rejected since and awaits a concluded impact assessment, or was found affected by one); an investigation that confirmed an out-of-specification result is a decided failing outcome, not a blocker. You also may not have recorded, submitted or investigated any of the pull's own tests, nor recorded an isolate picked from them or an identification of one ("You cannot accept a pull you pulled, documented, produced test data for or recorded an isolate or an identification of an isolate for."). The outcome is "does not meet" if any test code failed, otherwise "meets". It is stored on the pull together with the frozen results (each test's result, acceptance criterion, method, review signature, any investigation and its conclusion and, when isolates were picked, each isolate with its identification and whether it was reviewed), bound by your signature. The record of the study's lot is not changed.
- With a linked sample: it must have been collected on the pull date, not in the future, and not be evidence for another pull. Each required test code needs a reviewed, conforming analytical test created on or after the pull date (tests created earlier are ignored and reported). Any open investigation, one that confirmed an out-of-specification result, or an isolate picked from one of the sample's tests without a reviewed identification blocks acceptance; a conforming result also does not count while a reagent or standard lot it rests on was not fit for use, was rejected since and awaits a concluded impact assessment, or was found to affect it; a test that was under investigation counts only if the investigation was invalidated ("Testing is not complete: …" lists the reasons); with external evidence both the external sample and evidence reference are required ("Assign and complete the pull's tests, or link a sample or external stability evidence first." when none of the three exists).
- **Identity, session and PIN**: you must type your own username and re-enter your signature PIN for every signature; a wrong username, wrong PIN, expired session or locked PIN is refused with an inline message and nothing changes. Failed PIN attempts are counted and audited even though the action is rejected (five failures lock the PIN for 15 minutes).
- **Stale page**: if the record changed after the page opened: "Record changed. Reload and review before signing."
- Meaning text: "You reviewed the pull, its evidence and the linked testing outcome." For a pull tested in the system: "You reviewed the pull and the reviewed results of its tests. Your signature records how they compare with the acceptance criteria and freezes them with the pull; it does not change the record of the lot." Button **Sign and review**; success message "Pull accepted."; the pull becomes Accepted with its acceptance time.
- **Effect**: one transaction applies the change, raises the record revision by 1, writes the audit event `signed.<meaning>` and an immutable signature bound to the new revision.

## Related pages

- Pull record (plain name: opened from [Stability pulls](/stability/pulls/))
