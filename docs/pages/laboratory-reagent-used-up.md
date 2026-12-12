---
title: Record a reagent lot used up
urls: laboratory:reagent_used_up
views: laboratory.views.reagent_used_up
templates: ops/form.html
models: laboratory.ReagentLot, laboratory.StockEntry, core.AuditEvent
reviewed: 2026-12-07
summary: Record that a released reagent, standard or prepared solution lot is used up, so it takes no further use. This cannot be undone.
---

## Common tasks
### Record the lot as used up
1. In [[Reason]], say why the lot is used up.
2. Select [[Record used up]]. The lot record opens showing Used up.
### Leave without recording
1. Select [[Cancel]] to return to the lot record. Nothing changes.
## Good to know
- This cannot be undone.
- Solutions already prepared from it, and uses already recorded, are kept and keep their own dates.
- If the lot's stock is counted, what is left is written off in the same step with your reason. A lot is also recorded used up automatically when a use, preparation or count leaves nothing.
- A used-up lot is no longer offered for work, takes no more certificate files and is not offered as the source of a new solution.
- Only a released lot can be recorded as used up. To block a lot that is not released, or a faulty one, reject it instead.

## Purpose

Take a finished lot out of use without rejecting it.

## Who can use it

- Sign-in required. Roles: Analyst, Reviewer or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority.
- The page opens in the shared form dialog over the lot record; the page itself is the fallback without JavaScript.

## Layout

- Breadcrumbs (Reagents and standards, the lot, Record used up), title "Record LOT used up", the introduction "A used-up lot takes no further use and no solution is prepared from it. This cannot be undone; solutions already prepared from it keep their own dates.", the form in one panel, and a **Cancel** / **Record used up** row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record used up** | Always | Analyst, Reviewer, Quality; others receive 403 | Saves and opens the lot record with "Lot recorded as used up."; refusals appear as an error summary and your entries are kept (status 422) |
| **Cancel** | Always | Any | Returns to the lot record without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | `AuditEvent.reason` | Text, max 2000 | Yes | Why the lot is used up |
| Expected revision (hidden) | `ReagentLot.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Refusals**: "State why the lot is used up."; "This lot changed since you opened it. Review it and try again."; "The lot is already recorded as used up."; "Only a released lot is recorded as used up; reject it instead."
- **Effect**: in one transaction what is left in stock, if counted and above zero, is written off (an entry of kind "Written off" with your reason as its note, taking the balance to zero), the time and the person are stored, the revision rises by 1 and the audit event `reagent.used_up` is written with the lot before and after and the write-off entry (`stock`: entry, kind, change, left, unit). The database requires a used-up lot to have been released.
- **After it**: the lot shows Used up. The use gate refuses it ("Lot was recorded as used up on YYYY-MM-DD."), it is left out of the bench choices, the Resource use form, the lot choice for new prepared solutions, the register on method pages and the reagent reminders, and it can no longer receive an opening or a certificate file. It can still be rejected. A requalification of the lot awaiting approval is withdrawn in the same transaction, in your name, with the reason "The lot was recorded as used up." (event `reagent.requalification_withdrawn`).
- A lot whose stock reaches zero by a use, a count or a preparation is recorded used up by the same rule, automatically, with the same event, and no write-off entry (its balance is already zero).
- The record button is offered only on a released lot that is not used up.

## Related pages

- Reagent lot record (Cancel and success return here)
- [Reagents and standards](/laboratory/reagents/) (filter Used up)
