---
title: Review identification
urls: analytical:identification_review
views: analytical.isolate_views.identification_review
templates: ops/sign.html
models: analytical.IsolateIdentification, analytical.Isolate, core.ElectronicSignature, core.AuditEvent, core.PINCredential
reviewed: 2026-12-15
summary: Review the current identification of an isolate from lot testing, a stability pull, a reassessment or additional testing. Only a reviewer who recorded neither the isolate nor this identification can sign.
---

## Common tasks

### Review the identification

1. Check the organism, method, laboratory and report against your source records.
2. Enter your [[Signing username]], a [[Reason for signing]] and your [[Signature PIN]].
3. Select [[Sign and review]]. You return to the isolate.

### Find out why you cannot review

1. If [[Not permitted]] shows, read the reason and select [[Back to record]].

## Good to know

- After you sign, this identification never changes. A later identification can replace it, and this one is kept.
- You cannot review an isolate or identification you recorded, even with the reviewer role.
- If you review an identification for additional testing, another person must sign the comparison. This still applies if a later identification replaces the one you reviewed.
- The page signs the identification it showed. If someone replaced it meanwhile, signing is refused and you reload.
- Five wrong PINs in a row lock your PIN for 15 minutes. Failed attempts are recorded.

## Purpose

Preserve the current identification and its independent review with the signature meaning **reviewed**.

## Who can use it

- Sign-in required. **reviewer** role only; others, including admin alone, receive 403. An unknown isolate gives 404.
- Refused with a reason, no PIN control and status 403: "LI-n has no identification yet.", "The identification of LI-n is already reviewed.", "You recorded this isolate or its identification; another reviewer reviews it." or, once the lot is released or the pull or reassessment takes no more testing, the reason ("Lot LOT is released: the isolates of its tests and their identifications no longer change."; for a pull for example "This pull is accepted; its tests take no more work.")

## Layout

- Title "Review identification · LI-n". Breadcrumbs (Testing, Isolates, LI-n, Review identification), then a signing dialog (a plain card without JavaScript): the isolate and revision, what the signature means, the facts, the signer, the link "Enroll or change your signature PIN", the form, **Cancel** and **Sign and review**. Opening the page never signs.
- **Facts**: Isolate, Lot, Stability pull, Reassessment or Additional testing (with the sample), Picked from, Colony, Organism, Identified to, Gram stain and cell form, Method, System and library, Score or match, Identified on, Where ("In house" or the laboratory code and name), Report reference, Note, Recorded by and, for a replacement, Why it replaces the earlier one. Empty values are left out.
- **Denied**: a red "Not permitted" notice with the reason and **Back to record**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and review** | Not denied | Reviewer, independent | Signs; message "The identification of LI-n is reviewed."; returns to the isolate |
| **Cancel** | Not denied | Reviewer | Returns; nothing is signed |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Signing username | — | Text | Yes | Must equal your own username |
| Reason for signing | audit reason | Text, max 2000 | Yes | Recorded with the signature |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature |
| Expected revision (hidden) | `IsolateIdentification.revision` | Integer | Yes | Revision of the identification shown when the page opened |
| Identification (hidden) | `IsolateIdentification.id` | Integer | Yes | The identification the page showed; the one signed |

## Rules and hidden logic

- For additional testing, review advances the AT-n revision. Each isolate needs a reviewed current identification before quality can sign the comparison. The signed comparison closes the record to further identification work.

- Meaning text: "You have checked this identification against its source records: the isolate, the method's result and, from a contract laboratory, its report. Your signature freezes it; a later identification can replace it, and this one is kept."
- **Which identification**: the page carries the identification it showed (hidden); signing reviews that one, never whichever is current when you submit. One that is not this isolate's is refused with "Reload the page: it showed no identification of this isolate."
- **Checks at signing** (under the account, test, lot and isolate locks): the identification awaits review ("The identification of LI-n is already reviewed."); no later identification replaces it ("A later identification replaces this one: review the current identification."); you recorded neither the isolate nor this identification (403 with the independence reason); the lot, pull or reassessment still takes isolates. A stale record is refused with "Record changed. Reload and review before signing."
- **Effect**: one transaction stores the frozen content (schema `oq.lot-isolate-identification/1`: the isolate with its test and its lot and sample, stability pull or reassessment, and the identification with the replaced one's number and the reason) and its hash, sets the state to Reviewed with the signing time, raises the revision, raises the revision of a lot in Quarantine, of the pull or of the reassessment (so a disposition, acceptance or conclusion page opened earlier is refused as stale), and writes audit event `signed.reviewed` and an immutable signature bound to the new revision.
- **Effect on the decision**: once every isolate of the lot's, pull's or reassessment's tests has a reviewed current identification, those isolates no longer block the QC disposition, the pull's acceptance or the reassessment's conclusion.
- **PIN and session**: the usual refusals (no PIN, wrong PIN, lock, different username, expired session); failed attempts are audited though the review is refused.
- **Database guards**: a reviewed identification can no longer be changed, and one that a later identification replaces cannot be reviewed.

## Related pages

- Isolate record
- Record identification
- [Signature PIN](/signature-pin/)
