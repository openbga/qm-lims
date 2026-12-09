---
title: Set aside growth-promotion check
urls: laboratory:growth_check_set_aside
views: laboratory.growth_views.growth_check_set_aside
templates: ops/sign.html
models: laboratory.GrowthPromotionCheck, laboratory.ReagentLot, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-09
summary: Sign that a growth-promotion check was not a valid test, so it no longer counts for the lot's release, or for its use when it checked the medium in use. The check stays in the record. Quality, not its recorder.
---

## Common tasks
### Set aside the check
1. Check [[For]], [[Read on]], [[Outcome]], [[Procedure]] and [[Results]].
2. Enter [[Signing username]], explain in [[Reason for signing]] why the test was not valid, and enter [[Signature PIN]].
3. Select [[Sign and set aside]]. The lot record opens and shows the check as Set aside.
### Leave without signing
1. Select [[Cancel]]. If the page says you cannot sign, select [[Back to record]]. Nothing is signed.
## Good to know
- Set a check aside only when the test itself was not valid, for example the inoculum's count, the incubation or a control. A failed result does not by itself show that the test was not valid.
- You cannot set aside a check you recorded, whatever other roles you hold. Another quality person does.
- A set-aside check stays in the lot's record with its reason, and a new check is recorded. Whoever sets a check aside cannot then release the lot.
- A check for release is set aside while the lot awaits release, a check in use while the lot is released. Setting aside a failed check in use ends the stop it put on the lot's use.
- Re-enter your PIN for every signature. Five wrong PINs in a row lock it for 15 minutes, even though the action is refused.

## Purpose

Take a growth-promotion check out of force when the test was not valid, with meaning **set_aside**, keeping it in the lot's record: a check for release no longer counts for the lot's release, and a check of the medium in use no longer counts for its use.

## Who can use it

- Sign-in required. Role: Quality; other roles receive the standard 403 page.
- A Quality user who recorded the check ("You recorded this check, so you cannot set it aside. Another quality person does."), or opens a check already set aside ("This check is already set aside."), a check for release of a lot that no longer awaits release ("Growth-promotion checks are recorded and set aside while the lot awaits release.") or a check of the medium in use of a lot that is no longer released, for example rejected ("A check of the medium in use is recorded and set aside while the lot is released, and recorded only while it is not used up.") sees that reason, the facts and a **Back to record** link, with no PIN control (403).
- An account holding only the Admin role is refused (403). Admin plus Quality has exactly Quality's authority, and independence still applies.
- The lot record shows **Set aside check read YYYY-MM-DD** to a Quality user for a check in force recorded by someone else: a check for release while the lot awaits release, a check of the medium in use while the lot is released (used up included). It names the latest failed one, otherwise the latest, and is under **More** for a passed check.

## Layout

- Breadcrumbs (Reagents and standards, the lot, Set aside growth-promotion check), then a signing dialog (a plain card without JavaScript): the lot identifier and check revision, the meaning, key facts, signer, the link **Enroll or change your signature PIN**, the form, **Cancel** and the sign button. Opening the page never signs.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and set aside** | Not denied | Quality, not the recorder | Signs with meaning **set_aside**, marks the check Set aside and returns to the lot record with "Growth-promotion check set aside; it no longer counts for the lot's release." (for a check of the medium in use: "… for the lot's use.") |
| **Cancel** / Escape | Always | Any | Returns to the record; nothing is signed |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Name | `ReagentLot.name` | Display | — | The medium |
| For | `GrowthPromotionCheck.purpose` | Display | — | For release or Medium in use |
| Read on / Outcome / Procedure | `GrowthPromotionCheck.read_on`, `.passed`, `.procedure` | Display | — | Outcome reads Passed or Failed |
| Approved lot compared with | `GrowthPromotionCheck.compared_with` | Display | — | Identifier of the lot; blank when none |
| Reference medium | `GrowthPromotionCheck.reference_medium` | Display | — | Identifier and name of the culture medium a ratio or factor was calculated against; blank when none |
| Results | `GrowthPromotionCheck.results` | Display | — | One entry for each result: organism and strain ("Uninoculated medium" for sterility), what it checks, what was found (a ratio or factor with its minimum, an ecometric index or sterility count with its limit, a score or an observation) and Passed or Failed |
| Note | `GrowthPromotionCheck.note` | Display | — | Blank when none |
| Recorded | `GrowthPromotionCheck.recorded_at`, `.recorded_by` | Time and person | — | Who recorded the check and when |
| Signing username | — | Text | Yes | Must equal your own username |
| Reason for signing | `GrowthPromotionCheck.set_aside_reason` | Text, max 2000 | Yes | Why the test was not valid; kept on the check and recorded with the signature |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature; never shown again |
| Expected revision (hidden) | `GrowthPromotionCheck.revision` | Integer | Yes | Revision of the check shown when the page opened |
| Lot revision (hidden) | `ReagentLot.revision` | Integer | Yes | Revision of the lot shown when the page opened |

## Rules and hidden logic

- Meaning text: "You reviewed the check and find that the test itself was not valid (for example the inoculum's count, the incubation or a control). It no longer counts for the lot's release and stays in the lot's record; a new check is recorded." For a check of the medium in use it reads "the lot's use" in place of "the lot's release".
- **Checks at signing, on the records as locked**: the check is still in force ("This check is already set aside."); you did not record it ("You recorded this check, so you cannot set it aside. Another quality person does."); the lot is in the state the check was recorded in: awaiting release for a check for release ("Growth-promotion checks are recorded and set aside while the lot awaits release."), released for a check of the medium in use ("A check of the medium in use is recorded and set aside while the lot is released, and recorded only while it is not used up."); the database refuses it otherwise too; and the lot is at the revision you reviewed ("The lot changed since you opened this page. Review it and sign again.").
- **Stale page**: if the check changed after the page opened, the signature is refused ("Record changed. Reload and review before signing.").
- **Effect**: one transaction marks the check **Set aside** with the signer, the signature time and the reason, raises the lot's revision by 1, writes the audit event `reagent.growth_check_set_aside` on the lot (with the check, what it was for, its outcome and the day read) and `signed.set_aside`, and stores an immutable signature. What the check recorded is not changed.
- Whoever sets a check aside cannot release the lot ("You set aside a growth-promotion check of this lot, so you cannot release it."), whatever roles they hold.
- A lot whose only checks for release are set aside has no check in force and cannot be released until a new passing check is recorded.
- A released lot stopped by a failed check of the medium in use is used again once every failed check in use in force is set aside (and nothing else makes it unfit); a later check that passed does not lift the stop.
- **Identity, session and PIN**: you must type your own username and re-enter your signature PIN; a wrong username, wrong PIN, expired session or locked PIN is refused with an inline message and nothing changes. Failed PIN attempts are counted and audited even though the action is rejected.
- Not enforced by this page: whether the test was in fact invalid. That is your judgement.

## Related pages

- Reagent lot record (Cancel returns here)
- Record growth-promotion check and Release reagent lot for use
