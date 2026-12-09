---
title: Release reagent lot for use
urls: laboratory:reagent_release
views: laboratory.views.reagent_release
templates: ops/sign.html
models: laboratory.ReagentLot, laboratory.GrowthPromotionCheck, trending.Chart, trending.Evaluation, core.ElectronicSignature
reviewed: 2026-12-09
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
- You cannot release a lot if you recorded it, its opening, a certificate file, a standardization or a growth-promotion check of it, or set one aside, whatever other roles you hold.
- A lot past its last day of use, or dated in the future, is not released. A culture medium needs a passing check of a test organism's growth and no failed check in force.
- The lot is usable from your signature time until its last day of use. A lot with an in-use period also needs its opening recorded.
- Re-enter your PIN for every signature. Five wrong PINs in a row lock it for 15 minutes, even though the action is refused.
- Trend alerts lists out-of-trend alerts of a culture medium's checks not yet concluded. They do not block the release; whether they hold it is the laboratory's decision.

## Purpose

Review provenance, certificate, storage condition and dates and release a lot for use, with meaning **reviewed**.

## Who can use it

- Sign-in required. Role: Reviewer.
- Other roles receive the standard 403 page.
- A Reviewer who recorded the lot ("You recorded this lot, so you cannot release it."), recorded its opening ("You recorded this lot's opening, so you cannot release it."), attached one of its certificate files ("You attached a certificate file of this lot, so you cannot release it."), recorded one of its standardizations ("You recorded a standardization of this solution, so you cannot release it."), recorded a growth-promotion check of it ("You recorded a growth-promotion check of this lot, so you cannot release it."), set one aside ("You set aside a growth-promotion check of this lot, so you cannot release it."), opens a culture medium with no growth-promotion check in force ("Culture medium with no growth-promotion check: record one, read before the lot is released."), with checks of sterility alone in force ("Culture medium checked for sterility only: record a growth-promotion check of it, read before the lot is released.") or with a failed one in force ("A growth-promotion check of this culture medium, read on YYYY-MM-DD, failed: reject the lot, or a quality person who did not record the check sets it aside when the test itself was not valid.") or opens a lot that is not awaiting release ("This lot is not awaiting release.") sees that reason, the facts and a **Back to record** link, with no PIN control (403).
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
| Checks set aside | `GrowthPromotionCheck.passed`, `.read_on`, `.set_aside_by`, `.set_aside_reason` | Display | — | Culture media with a set-aside check: each as "Passed or Failed, read on YYYY-MM-DD, set aside by NAME: REASON" |
| Growth promotion | `GrowthPromotionCheck.read_on`, `.recorded_by`, `.procedure` | Display | — | Culture media only: each passing check in force as "Passed, read on YYYY-MM-DD, recorded by NAME (PROCEDURE)", followed by ", sterility only" for a check of sterility alone |
| Trend alerts | — | Display, amber | — | Culture media awaiting release whose checks raised out-of-trend alerts that no evaluation has concluded: "N not concluded", with each alert in words ("<quantity> of <organism strain> (<result>, read YYYY-MM-DD) on TC-n, not evaluated" or "under evaluation in OOT-n, not concluded") and "Quality evaluates them; they do not block the release." |
| Recorded by | — | Display | — | The person who recorded the lot. For a prepared solution Supplier is blank and Supplier lot is its batch number |
| Signing username | — | Text | Yes | Must equal your own username |
| Reason for signing | `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the signature |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature; never shown again |
| Expected revision (hidden) | `ReagentLot.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Preconditions**: awaiting release ("This lot is not awaiting release."); you did not record it ("You cannot release a lot you recorded."), record its opening, attach one of its certificate files or record one of its standardizations or one of its growth-promotion checks, set aside or not, or set one aside (the messages above); for a culture medium, a passing growth-promotion check in force with a result of a test organism and none in force that failed (the refusals above, also checked again when you sign); last day of use not passed ("The lot has already expired."); receipt or preparation date not in the future ("Receipt or preparation cannot be dated in the future."); for a prepared solution, every lot it was prepared from, at any depth, is released ("Every lot the solution was prepared from must be released for use."). Expiry or rejection of those lots, and a volumetric solution's missing standardization, are not rechecked at release; they are checked at each use. An attached certificate file, a recorded standardization and a growth-promotion check recorded or set aside raise the lot's revision, so a page opened before it is stale.
- **Trend alerts**: read from the trend charts of media performance that follow the lot's medium, for the person who signs to see. They are not a precondition: the release is signed with them or without.
- Meaning text: "You reviewed the provenance, certificate, storage condition and dates and release this lot." For a culture medium: "You reviewed the provenance, certificate, storage condition and dates, and the growth-promotion check, and release this lot." Success message: "Lot released for use." The release time is the signature time.
- **Identity, session and PIN**: you must type your own username and re-enter your signature PIN for every signature; a wrong username, wrong PIN, expired session or locked PIN is refused with an inline message and nothing changes. Failed PIN attempts are counted and audited even though the action is rejected (five failures lock the PIN for 15 minutes).
- **Stale page**: if the record changed after the page opened: "Record changed. Reload and review before signing."
- **Effect**: one transaction applies the change, raises the record revision by 1, writes the audit event `signed.<meaning>` and an immutable signature bound to the new revision.

## Related pages

- Reagent lot record (Cancel returns here)
