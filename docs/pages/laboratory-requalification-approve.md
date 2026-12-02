---
title: Approve requalification of a reagent lot
urls: laboratory:requalification_approve
views: laboratory.requalification_views.requalification_approve
templates: ops/sign.html
models: laboratory.Requalification, laboratory.ReagentLot, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-02
summary: Sign the approval of a recorded requalification, which makes its new day the lot's last day of use from the moment you sign. Quality role, not the person who recorded it.
---

## Common tasks
### Approve the requalification
1. Check [[Last day of use now]], [[New last day of use]], [[Tested on]], [[Procedure]] and [[Evidence]].
2. Enter [[Signing username]], [[Reason for signing]] and [[Signature PIN]].
3. Select [[Sign and approve]]. The lot record opens with the new last day of use.
### Leave without signing
1. Select [[Cancel]]. If the page says you cannot sign, select [[Back to record]]. Nothing is signed.
## Good to know
- You cannot approve a requalification you recorded, whatever other roles you hold. Another quality person does.
- The new day holds from your signature time. Work done with the lot before keeps the dates in force then.
- Solutions already prepared from the lot keep their own last day of use.
- If the lot or the requalification changed since you opened the page, the signature is refused: review and sign again.
- Re-enter your PIN for every signature. Five wrong PINs in a row lock it for 15 minutes, even though the action is refused.

## Purpose

Review the evidence against the laboratory's procedure and approve the new last day of use of a lot, with meaning **requalified**.

## Who can use it

- Sign-in required. Role: Quality; other roles receive the standard 403 page.
- A Quality user who recorded the requalification ("You recorded this requalification, so you cannot approve it. Another quality person does.") or opens one that no longer awaits approval ("This requalification no longer awaits approval.") or that the lot no longer allows ("This requalification cannot be approved:" with the reason, then "Withdraw it.", for example when its new day has passed) sees that reason, the facts and a **Back to record** link, with no PIN control.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus Quality has exactly Quality's authority, and independence still applies.
- The record's **Approve requalification** button is shown only to Quality users other than the recorder, while one awaits approval.

## Layout

- Breadcrumbs (Reagents and standards, the lot, Approve requalification), then a signing dialog (a plain card without JavaScript): the lot identifier and requalification revision, the meaning, key facts, signer, the link **Enroll or change your signature PIN**, the form, **Cancel** and the sign button. Opening the page never signs.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and approve** | Not denied | Quality, not the recorder | Signs with meaning **requalified**, sets the lot's last day of use and returns to the record with "Requalification approved; last day of use YYYY-MM-DD." |
| **Cancel** / Escape | Always | Any | Returns to the record; nothing is signed |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Name / Kind / Supplier lot | `ReagentLot.name`, `.kind`, `.lot_number` | Display | — | From the lot record |
| Last day of use now / Expiry date / Opened / In-use period after opening | `ReagentLot.last_use_on`, `.expiry_date`, `.opened_on`, `.in_use_days` | Display | — | The lot's dates now; Opened reads "Not recorded" when it was not opened; the last day of use says what set it when it is not the expiry date |
| New last day of use / Tested on / Procedure / Evidence | `Requalification.new_last_use_on`, `.tested_on`, `.procedure`, `.evidence` | Display | — | What was recorded |
| Recorded | `Requalification.recorded_at`, `.recorded_by` | Time and person | — | Who recorded it and when |
| Signing username | — | Text | Yes | Must equal your own username |
| Reason for signing | `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the signature |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature; never shown again |
| Expected revision (hidden) | `Requalification.revision` | Integer | Yes | Revision of the requalification shown when the page opened |
| Lot revision (hidden) | `ReagentLot.revision` | Integer | Yes | Revision of the lot shown when the page opened |

## Rules and hidden logic

- Meaning text: "You reviewed the evidence against the laboratory's procedure and approve YYYY-MM-DD as the lot's new last day of use. It holds from the moment you sign; work done with the lot before keeps the dates in force then, and solutions already prepared from it keep their own last day."
- **Checks at signing, on the records as locked**: it still awaits approval ("This requalification no longer awaits approval."); you did not record it ("You recorded this requalification, so you cannot approve it. Another quality person does."); the lot is at the revision you reviewed ("The lot changed since you opened this page. Review it and sign again."); and the lot is checked again as for recording: still a released purchased lot, not rejected or used up, with the new day later than its last day of use now, not before today and at most ten years from today (the refusals of Record requalification). A requalification whose new day has passed or been overtaken is refused.
- **Stale page**: if the requalification changed after the page opened, the signature is refused ("Record changed. Reload and review before signing.").
- **Effect**: one transaction marks the requalification **Approved** with the approver, the signature time and the lot's earlier last day of use, sets the lot's requalified last day of use and time, raises the lot revision by 1, writes the audit events `reagent.requalified` (lot before and after) and `signed.requalified`, and stores an immutable signature.
- **What the new day does**: it replaces the expiry date from the signing moment. A lot opened after that moment still ends its in-use period first when that comes before the new day; a lot opened before it takes the new day. A check for a moment before the signing keeps the earlier dates. Solutions already prepared from the lot keep their own last day. A later solution is limited by the lot's last day in force when it is prepared.
- **Identity, session and PIN**: you must type your own username and re-enter your signature PIN; a wrong username, wrong PIN, expired session or locked PIN is refused with an inline message and nothing changes. Failed PIN attempts are counted and audited even though the action is rejected.
- Not enforced by this page: whether the evidence meets the laboratory's acceptance criteria. That is your judgement.

## Related pages

- Reagent lot record (Cancel returns here)
- Record requalification and Withdraw requalification
