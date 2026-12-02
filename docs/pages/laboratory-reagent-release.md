---
title: Release reagent lot for use
urls: laboratory:reagent_release
views: laboratory.views.reagent_release
templates: ops/sign.html
models: laboratory.ReagentLot, core.ElectronicSignature
reviewed: 2026-12-02
summary: Sign the release of a reagent, standard or prepared solution lot after reviewing its provenance, certificate, storage condition and dates. Reviewer role, not the person who recorded it.
---

## Common tasks
### Release the lot
1. Check [[Name]], [[Supplier]], [[Supplier lot]], [[Last day of use]], [[Storage condition]], [[Certificate]] and [[Certificate files]].
2. Enter [[Signing username]], [[Reason for signing]] and [[Signature PIN]].
3. Select [[Sign and review]]. The lot record opens, released for use.
### Leave without signing
1. Select [[Cancel]]. If the page says you cannot sign, select [[Back to record]]. Nothing is signed.
## Good to know
- You cannot release a lot you recorded, whose opening you recorded, to which you attached a certificate file or whose standardization you recorded, whatever other roles you hold.
- A lot past its last day of use, or one dated in the future, cannot be released.
- A prepared solution is released only when every lot it was prepared from, at any depth, is released.
- The lot is usable from your signature time until its last day of use. A lot with an in-use period also needs its opening recorded.
- Re-enter your PIN for every signature. Five wrong PINs in a row lock it for 15 minutes, even though the action is refused.

## Purpose

Review provenance, certificate, storage condition and dates and release a lot for use, with meaning **reviewed**.

## Who can use it

- Sign-in required. Role: Reviewer.
- Other roles receive the standard 403 page.
- A Reviewer who recorded the lot ("You recorded this lot, so you cannot release it."), recorded its opening ("You recorded this lot's opening, so you cannot release it."), attached one of its certificate files ("You attached a certificate file of this lot, so you cannot release it."), recorded one of its standardizations ("You recorded a standardization of this solution, so you cannot release it.") or opens a lot that is not awaiting release ("This lot is not awaiting release.") sees that reason, the facts and a **Back to record** link, with no PIN control (403).
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority, and independence rules (no self-review) still apply.

## Layout

- Breadcrumbs, then a signing dialog (a plain card without JavaScript): the lot identifier and revision, the meaning, key facts, signer, the link **Enroll or change your signature PIN**, the form, **Cancel** and the sign button. Opening the page never signs.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and review** | Not denied | Role: Reviewer | Signs with meaning **reviewed**; returns to the record with a confirmation message |
| **Cancel** / Escape | Always | Any | Returns to the record; nothing is signed |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Name / Supplier / Supplier lot / Last day of use / Storage condition / In-use period after opening / Certificate | `ReagentLot.name`, `.registered_supplier`, `.lot_number`, `.last_use_on`, `.storage_condition`, `.in_use_days`, `.certificate_ref` | Display | — | From the lot record (the certificate reference, not its link); the in-use period is shown as days, blank when none |
| Certificate files | `ReagentCertificate` | Count | — | How many certificate files are attached to the lot |
| Recorded by | — | Display | — | The person who recorded the lot. For a prepared solution Supplier is blank and Supplier lot is its batch number |
| Signing username | — | Text | Yes | Must equal your own username |
| Reason for signing | `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the signature |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature; never shown again |
| Expected revision (hidden) | `ReagentLot.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Preconditions**: awaiting release ("This lot is not awaiting release."); you did not record it ("You cannot release a lot you recorded."), record its opening, attach one of its certificate files or record one of its standardizations (the messages above); last day of use not passed ("The lot has already expired."); receipt or preparation date not in the future ("Receipt or preparation cannot be dated in the future."); for a prepared solution, every lot it was prepared from, at any depth, is released ("Every lot the solution was prepared from must be released for use."). Expiry or rejection of those lots, and a volumetric solution's missing standardization, are not rechecked at release; they are checked at each use. An attached certificate file or a recorded standardization raises the lot's revision, so a page opened before it is stale.
- Meaning text: "You reviewed the provenance, certificate, storage condition and dates and release this lot." Success message: "Lot released for use." The release time is the signature time.
- **Identity, session and PIN**: you must type your own username and re-enter your signature PIN for every signature; a wrong username, wrong PIN, expired session or locked PIN is refused with an inline message and nothing changes. Failed PIN attempts are counted and audited even though the action is rejected (five failures lock the PIN for 15 minutes).
- **Stale page**: if the record changed after the page opened: "Record changed. Reload and review before signing."
- **Effect**: one transaction applies the change, raises the record revision by 1, writes the audit event `signed.<meaning>` and an immutable signature bound to the new revision.

## Related pages

- Reagent lot record (Cancel returns here)
