---
title: Conclude investigation
urls: analytical:conclude
views: analytical.views.conclude
templates: analytical/sign.html, analytical/_summary.html
models: analytical.Investigation, analytical.AnalyticalTest, core.ElectronicSignature, core.PINCredential
reviewed: 2026-12-14
summary: Quality signs the conclusion that closes an investigation: the out-of-specification result is confirmed, or invalidated for a documented assignable laboratory cause.
---

## Common tasks
### Confirm the out-of-specification result
1. Choose [[Out-of-specification result confirmed]] under [[Outcome]] and write the [[Conclusion]].
2. Enter your [[Signing username]] and [[Signature PIN]], then select [[Sign conclusion]].
### Invalidate the original result
1. Choose [[Original result invalidated: assignable cause]] and describe the [[Assignable laboratory cause]] with its evidence.
2. Write the [[Conclusion]], enter your username and PIN, and select [[Sign conclusion]].
### Name the nonconformance
1. While none is recorded, enter the [[Quality system]] and [[Nonconformance number]], or write [[Reason no nonconformance is needed]]. Not both.
### Request a nonconformance before signing

1. Select [[Request Lab Ops nonconformance]] beside the number field.
2. Choose a [[Proposed severity for Lab Ops]] and select [[Request Lab Ops nonconformance]].
3. Reopen the conclusion from the record to sign with the saved request.

## Good to know
- A confirmed result needs a reference, a Lab Ops request that is waiting or delivered, or the reason none is needed. A request whose delivery stopped must be cancelled first.
- Invalidation needs a documented cause and at least one reviewed retest or resample, none of them out of specification.
- The original must be reviewed and every authorized retest or resample finished before you can conclude.
- You cannot conclude if you opened the investigation, wrote its entries or generated its test data.
- A confirmed out-of-specification result keeps blocking the lot's QC disposition.

## Purpose

Quality signs the conclusion that closes an investigation: the original result is confirmed or invalidated for an assignable laboratory cause.

## Who can use it

- Sign-in required. **Quality** only; others receive 403.
- Never the user who opened the investigation, who generated data for the original or any linked test (observation recorders including superseded ones, submitters, batch QC recorders), or who authored an assessment, hypothesis, evidence or impact entry. Escalation and authorized-retest entries are not counted. These people are also barred from signing the lot's QC disposition, which additionally excludes whoever recorded or corrected the lot's receipt details, whoever recorded, corrected or withdrew a supplier certificate of the lot, and whoever sampled or recorded its sampling records.
- Requires an enrolled signature PIN.
- **Admin** alone, or a superuser without a lab role, receives 403 when opening the page or posting it; admin is not a scientific role. Admin together with the required role may act, subject to the same independence rules.

## Layout

- Card "Conclude INV-n": "Your signature records concluded for INV-n at record revision N", summary (with Nonconformance when one is recorded), signer, PIN link, form, **Cancel**, **Sign conclusion**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign conclusion** | Always | Quality | "INV-n concluded."; returns to the investigation, which shows Conclusion |
| **Cancel** | Always | Quality | Nothing signed |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Outcome | `Investigation.outcome` | "Original result invalidated: assignable cause" or "Out-of-specification result confirmed" | Yes | Decision |
| Assignable laboratory cause | `Investigation.assignable_cause` | Text, max 4000 | For invalidation | "Required to invalidate the original result; cite the supporting evidence." |
| Conclusion | `Investigation.conclusion` | Text, max 2000 | Yes | Rationale |
| Quality system | `Nonconformance.system` | Text, max 80 | With the number | Shown only while none is recorded; starts with the system of the latest reference recorded |
| Nonconformance number | `Nonconformance.number` | Text, max 60 | With a link; or the reason, where one is required | Its number in that system; without a number and a link nothing is recorded, whatever the system says |
| Link | `Nonconformance.link` | https:// or http:// address, max 500 | No | Its address in that system |
| Reason no nonconformance is needed | `Investigation.nonconformance` | Text, max 2000 | For a confirmed result without a nonconformance | Shown only while none is recorded; "Required for a confirmed result when no nonconformance is given." |
| Signing username | — | Text | Yes | Must equal your own username |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature |
| Expected revision (hidden) | `Investigation.revision` | Integer | Yes | Revision when the page opened |
| Proposed severity for Lab Ops | Saved request | Minor, Major or Critical | When requesting Lab Ops | Lab Ops staff review the proposal |

## Rules and hidden logic

- When the page says **Inspection held**, conclude from the existing evidence against the original requirements. Quality must reconcile the inspection separately. The conclusion leaves that hold in place.

- **Checked before the PIN form opens** (on opening and on submitting, with the same rules the signature uses): no PIN field is shown and no PIN checked when a conclusion is impossible. Redirects to the investigation with the first applicable warning: "Lot LOT-TEST-001 is no longer in quarantine." (for a stability test the pull's reason instead); "This investigation is already closed."; "You cannot conclude an investigation of your own work."; "Record the laboratory assessment first."; "The original result needs independent data review first."; "Authorized retests or resamples are still incomplete.". Outcome-specific rules (assignable cause, conforming reviewed retest) are checked on signing.
- **Preconditions**: investigation open ("This investigation is already closed."); not your own work, as defined above ("You cannot conclude an investigation of your own work."); assessment recorded ("Record the laboratory assessment first."); original Reviewed, Invalidated or Not completed ("The original result needs independent data review first."; an original recorded as not completed opened the investigation with readings outside the limits, which are what is investigated); no authorized retest still open or awaiting review ("Authorized retests or resamples are still incomplete."); lot in quarantine (or, for a stability test, the pull open for testing: pulled, not accepted, study active; once the study is closed its pulls take no more testing).
- **Invalidation** also needs: a cause ("Invalidation requires a documented assignable cause."); no reviewed retest out of specification ("A retest or resample is also out of specification; the result cannot be invalidated."); at least one reviewed retest ("Invalidation requires a reviewed retest or resample result to report."); no retest or resample recorded as not completed with readings outside the limits ("T-n could not be completed and held readings outside the limits; the result cannot be invalidated.").
- **Effect**: phase becomes Closed with time; a reviewed original becomes Invalidated (an original that is Not completed stays so) on invalidation; lot revision (for a stability test the pull revision, never the lot) rises by 1; `signed.concluded` and an immutable signature are stored. A confirmed result keeps blocking disposition of a lot; a confirmed result of a stability test is an outcome of the pull's study and does not stop the pull from being accepted.
- **Nonconformance**: while none is recorded the page offers the three fields and the reason. A confirmed result needs a nonconformance or the reason: "A confirmed out-of-specification result is concluded with its nonconformance, or with the reason none is needed." (on Nonconformance number). Giving both is refused: "Give either the nonconformance or the reason none is needed, not both.". An invalidated result needs neither; if one is given it is kept. A nonconformance entered here is recorded inside the signed transition (`nonconformance.recorded`, "Nonconformance recorded at the conclusion."); if one was recorded meanwhile: "A nonconformance is already recorded. Correct it from the record if it is the wrong one." The signed conclusion keeps it as the investigation's frozen nonconformance (the reference, the active Lab Ops request or the reason none is needed), shown on the record as "Kept by the signed conclusion" or "None needed, as signed with the conclusion". Recording or correcting a nonconformance from the record raises the revision, so this page opened before is refused as stale.
- **Stale page, identity, session and PIN** messages as for other signings: "Record changed. Reload and review before signing."; "Enter your own signing username and PIN."; "Session expired. Sign in again before signing."; "Signature PIN was not accepted."; five failures lock for 15 minutes.
- **Lab Ops request**: the link appears when the connection and module are available and the record has neither a reference nor a saved request. A reviewer or quality can request one while the investigation is open. Reviewers reach the request through **Record nonconformance**. This form checks the revision and saves an unsigned request, returns to the record and writes `nonconformance.lab_ops_requested` under the requester. A request opened from this page's link is kept as made "At the conclusion"; one opened from **Record nonconformance** as "From the record". The link is offered on Lab Ops's answer of the last minute; saving the request asks Lab Ops again.
- **Signing with a request**: a request that is waiting for delivery or delivered takes the place of the manual fields and the reason field. The signature keeps the delivered reference or the waiting request as shown. Later delivery leaves the signed evidence intact.
- **A request whose delivery stopped** (Lab Ops refused it for good) does not count, whatever the outcome: the page returns to the record with "Lab Ops delivery stopped for this request, so the conclusion cannot keep it. Quality cancels the request and enters a reference by hand first." The signing service and the database refuse it too. Quality cancels the request from the record, then a reference is entered by hand.

## Related pages

- Investigation record (return target).
- [Signature PIN](/signature-pin/)
