---
title: Conclude impact assessment
urls: impact:conclude
views: impact.views.assessment_conclude
templates: ops/sign.html
models: impact.Assessment, impact.Item, stability.Hold, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-14
summary: Sign the conclusion of an impact assessment on the records and decisions shown. Quality only, never someone who took part in the assessment or in the work it assesses.
---

## Common tasks

### Conclude the assessment

1. Check the counts and the affected records shown.
2. Enter your [[Signing username]], a [[Reason for signing]] and your [[Signature PIN]].
3. Select [[Sign and conclude]]. You return to the record.

### Name the nonconformance

1. While none is recorded, enter the [[Quality system]] and [[Nonconformance number]], or write [[Reason no nonconformance is needed]]. Not both.
2. It is required when any record is decided affected.

### Find out why you cannot conclude

1. If [[Not permitted]] shows, read the reason and select [[Back to record]].

### Request a nonconformance before signing

1. Select [[Request Lab Ops nonconformance]] beside the number field.
2. Choose a [[Proposed severity for Lab Ops]] and select [[Request Lab Ops nonconformance]].
3. Reopen the conclusion from the record to sign with the saved request.

## Good to know

- Every record needs a decision, and the cause must find nothing that is not in the assessment. Otherwise the page says "N record(s) have no decision." or asks you to find affected records again.
- You cannot conclude an assessment you started, added or decided a record of, placed a hold through, or produced test data for.
- A Lab Ops request counts while it is waiting for delivery or delivered. One whose delivery stopped does not: cancel it and enter a reference by hand first.
- Concluding freezes the records and decisions. Holds placed through the assessment stay until released.
- Five wrong PINs in a row lock your PIN for 15 minutes. Failed attempts are recorded.

## Purpose

Signs the conclusion with meaning **impact_assessed**. The records and decisions are frozen as evidence.

## Who can use it

- Sign-in required. **quality** role only; others, and an account holding only Admin, receive 403.
- Refused with a reason and no PIN control (403): "You started this assessment, added or decided one of its records, placed one of its holds or took part in the work it assesses. Another quality person concludes it."; "This impact assessment is no longer open."; or the blockers below.

## Layout

- Breadcrumbs (Impact assessments, IA-n, Conclude), then a signing dialog (a plain card without JavaScript): the record and revision, the meaning, key facts, the signer, the link to enrol or change the PIN, the form, **Cancel** and **Sign and conclude**. Opening the page never signs.
- **Key facts**: Assessment, Cause, Period of concern, Nonconformance (when one is recorded), Records ("N affected · N not affected"), then one line for each affected record (up to 30, then "N more affected, listed on the record").
- **Denied**: the facts, a red "Not permitted" notice with the reason and **Back to record**; the page answers 403.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and conclude** | Not denied | Quality, not an author | Signs with meaning **impact_assessed**; message "IA-n concluded."; returns to the record |
| **Cancel** | Always | Quality | Returns; nothing is signed |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Assessment, Cause, Period of concern, Records | — | Display | — | What the signature binds |
| Signing username | — | Text | Yes | Must equal your own username |
| Quality system | `Nonconformance.system` | Text, max 80 | With the number | Shown only while none is recorded; starts with the system of the latest reference recorded |
| Nonconformance number | `Nonconformance.number` | Text, max 60 | With a link; or the reason, where one is required | Its number in that system; without a number and a link nothing is recorded, whatever the system says |
| Link | `Nonconformance.link` | https:// or http:// address, max 500 | No | Its address in that system |
| Reason no nonconformance is needed | `Assessment.evidence` | Text, max 2000 | When a record is decided affected and no nonconformance is given | Shown only while none is recorded; "A record is decided affected: required when no nonconformance is given." when required |
| Reason for signing | `Assessment.decision_reason`, audit reason | Text, max 2000 | Yes | Recorded with the signature and shown on the record |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature |
| Expected revision (hidden) | `Assessment.revision` | Integer | Yes | Revision shown when the page opened |
| Proposed severity for Lab Ops | Saved request | Minor, Major or Critical | When requesting Lab Ops | Lab Ops staff review the proposal |

## Rules and hidden logic

- Meaning text: "You conclude the impact assessment on the records and decisions shown. They are frozen with your signature. Holds placed through it stay until released on their own pages; withdrawing or amending a certificate, retesting and the manufacturer's decisions on released material are separate."
- **Authors** who cannot conclude: whoever started it; whoever added a record by hand (a record found from the cause has no author); whoever recorded a decision on a record at any time, also one changed later (read from the audit trail); whoever placed a hold through it; whoever used the failed equipment or reagent lot in the period, or recorded the contract laboratory's reports dated in it; and the data and investigation authors of its tests and of every test of its lots (observations including corrected originals, submission, QC batch records and investigation entries).
- A guided step counts as use even if its note was corrected or its worksheet cancelled. The person who used that resource in the period cannot conclude the assessment, even when the worksheet has no sample or test.
- **Blockers**, checked again under the lock when signing: "N record(s) have no decision." and "The cause finds N record(s) that are not in the assessment: find affected records again." A change to any record since the page opened raises the revision and the signing fails as stale: "Record changed. Reload and review before signing."
- **Nonconformance**: while none is recorded the page offers the fields and the reason. When any record is decided affected, one of them is required: "An assessment that found a record affected is concluded with its nonconformance, or with the reason none is needed." (on Nonconformance number). Giving both is refused: "Give either the nonconformance or the reason none is needed, not both.". Without an affected record both are optional. One entered here is recorded inside the signed transition (`nonconformance.recorded`, "Nonconformance recorded at the conclusion."); if one was recorded meanwhile: "A nonconformance is already recorded. Correct it from the record if it is the wrong one." Recording or correcting from the record raises the revision, so this page opened before is refused as stale.
- **Identity, session and PIN**: you type your own username and re-enter the PIN for every signature. A wrong username or PIN, an expired session or a locked PIN is refused inline and nothing changes. Failed PIN attempts are counted and audited even though the action is rejected.
- **Effect**: one transaction sets the state to Concluded with the time and the reason, freezes the evidence `oq.impact-assessment/1` (every record with its label, current status, origin, basis, decision, reason, follow-up, who decided and when, its hold and the hold's state; the counts affected and not affected; the author identifiers; and the nonconformance, or the reason none is needed, when there is one), raises the revision, and writes the audit event `signed.impact_assessed` and an immutable signature bound to the new revision.
- **Database guards**: a concluded assessment must carry that evidence and a reason, and can no longer be changed or deleted, nor can its records.
- The assessment changes none of the records it names. Withdrawing or amending a certificate, retesting and decisions on material already released are done on their own pages.
- **Lab Ops request**: the link appears when the connection and module are available and the record has neither a reference nor a saved request. Quality can request one while the assessment is open, including from **Record nonconformance**. This form checks the revision and saves an unsigned request, returns to the record and writes `nonconformance.lab_ops_requested` under the requester. A request opened from this page's link is kept as made "At the conclusion"; one opened from **Record nonconformance** as "From the record". The link is offered on Lab Ops's answer of the last minute; saving the request asks Lab Ops again.
- **Signing with a request**: a request that is waiting for delivery or delivered takes the place of the manual fields and the reason field. The signature keeps the delivered reference or the waiting request as shown. Later delivery leaves the signed evidence intact.
- **A request whose delivery stopped** (Lab Ops refused it for good) does not count, whether or not a record is affected: the page shows **Not permitted** with "Lab Ops delivery stopped for this request, so the conclusion cannot keep it. Quality cancels the request and enters a reference by hand first." The signing service and the database refuse it too. Quality cancels the request from the record, then a reference is entered by hand.

## Related pages

- Impact assessment record (Cancel returns here)
- Withdraw impact assessment
- [Signature PIN](/signature-pin/)
