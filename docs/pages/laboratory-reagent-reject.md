---
title: Reject reagent lot
urls: laboratory:reagent_reject
views: laboratory.views.reagent_reject
templates: ops/form.html, ops/sign.html
models: laboratory.ReagentLot, laboratory.StockEntry, core.AuditEvent, core.ElectronicSignature
reviewed: 2026-12-07
summary: Reject a reagent, standard or prepared solution lot so it can no longer be used. A lot never used needs a reason; a lot already used is rejected by quality with a signature. Rejection is permanent.
---

## Common tasks
### Reject a lot that was never used
1. In [[Reason]], say why the lot is rejected.
2. Select [[Reject lot]]. The lot record opens showing Rejected.
### Reject a lot that was used
1. As quality, check the facts on the signing page, including [[First used]].
2. Enter your signing username, PIN and the reason, then select [[Sign and reject]].
3. The impact assessment form opens for the work done with the lot.
### Leave without rejecting
1. Select [[Cancel]] to return to the lot record. Nothing changes.
## Good to know
- Rejection cannot be undone.
- A lot that was used, directly, through a solution prepared from it or by a quantity recorded as used, is rejected only by quality, with a signature.
- After a signed rejection, results recorded with the lot are held from review and approval until a concluded impact assessment decides them.
- A lot already released for use, or recorded as used up, can be rejected too.
- If the lot's stock is counted, what is left is written off in the same step, with your reason, and the lot's stock then reads zero.

## Purpose

Permanently block a lot (and anything prepared from it). A lot never used is rejected with a reason alone. A lot that was used is rejected with quality's signature, and the impact assessment of the work done with it follows.

## Who can use it

- Sign-in required. Roles: Analyst, Reviewer or Quality; others receive 403.
- A lot that was used (a recorded use of it, a quantity recorded as used from its stock, a solution prepared from it, or a use of such a solution) is rejected by **Quality** only. Analysts and reviewers see the refusal "This lot has been used. A quality person rejects it with a signature, and the work done with it is decided in an impact assessment." (403), and an already rejected lot shows "The lot is already rejected." (403).
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority, and independence rules (no self-review) still apply.

## Layout

- **Never-used lot**: breadcrumbs (Laboratory, Reagents and standards, the lot, Reject), title "Reject LOT", the introduction "Rejection is permanent and blocks the lot and any solution prepared from it.", the form in one panel, and a **Cancel** / submit row.
- **Used lot**: the signing page "Reject IDENTIFIER" with facts Name, Kind, Supplier lot, First used, Solutions prepared from it, Uses of the lot and of those solutions, Released; the signature form, **Cancel** and **Sign and reject**. The meaning text says the rejection is permanent, that results already recorded with the lot and its solutions are held from review and approval until a concluded impact assessment of the lot decides them, and that the assessment is offered next.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Reject lot** | Always (the lot record offers it only while not rejected); for a used lot the signing page replaces it | Analyst, Reviewer or Quality; others receive 403 | Saves and opens the lot record with "Lot rejected."; domain refusals appear as an error summary and your entries are kept (status 422) |
| **Sign and reject** | The lot was used | Quality | Signs with meaning `rejected`, then opens New impact assessment for this lot with "Lot rejected. Start the impact assessment of the work done with it since DAY." (DAY is the first use). Failed credentials are audited and the lot is unchanged |
| **Cancel** | Always | Any | Returns without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | `AuditEvent.reason` | Text, max 2000 | Yes | Why the lot is rejected (also on the signing page of a used lot, with signing username, signature PIN and a hidden expected revision) |

## Rules and hidden logic

- The lot must exist (404 otherwise). A lot may be rejected from Awaiting release or Released, including one recorded as used up; it then shows Rejected.
- Messages: "State why the lot is rejected."; "The lot is already rejected."
- Rejection is irreversible; the database refuses any other change. Solutions prepared from the lot, whichever of their lots it is, fail the use gate ("Source lot … was rejected.") but are not themselves marked rejected. Earlier recorded uses are kept for impact assessment.
- **Stock**: when the lot's stock is counted and above zero, an entry of kind "Written off" (your reason as its note) takes it to zero in the same transaction, before the lot is rejected, for both the unsigned and the signed rejection. The unsigned event `reagent.rejected` carries the entry (`stock`); the signed rejection records it in its own event `reagent.stock_written_off`, in the same transaction. A rejected lot's stock never changes again and is no longer shown as in stock.
- Solutions prepared from it fail the use gate but keep their own state label.
- **Never used**: unsigned; event `reagent.rejected`. If the lot has been used by the time you save, it is refused with the used-lot message.
- **Used**: signature meaning `rejected` by Quality, PIN re-entered, revision checked; event `signed.rejected`; the state change, signature and audit commit together. Everyone who recorded work with the lot may still reject it; there is no independence rule on this page.
- Either way, a requalification of the lot awaiting approval is withdrawn in the same transaction, in your name, with the reason "The lot was rejected." (event `reagent.requalification_withdrawn`).
- Afterwards each result recorded with the lot or its solutions is held until a concluded impact assessment of this lot decides it (see Test record).

## Related pages

- Reagent lot record
- New impact assessment (opens after a signed rejection)
