---
title: Withdraw from reserve sample
urls: stability:reserve_withdraw
views: stability.storage_views.reserve_withdraw
templates: ops/form.html
models: stability.ReserveSample, stability.ReserveCustody, core.AuditEvent
reviewed: 2026-12-04
summary: Record a quantity taken from a reserve sample for a stated purpose, with what is left afterwards. A withdrawal takes at most what is left.
---

## Common tasks
### Record a withdrawal
1. Enter the [[Quantity withdrawn]] in the reserve's unit and choose the [[Purpose]].
2. Enter the investigation, complaint or request ID in [[Reference]], if there is one.
3. Enter the [[Reason]] and select [[Record withdrawal]]. The record opens with what is left.
### Check what is left first
1. Read the introduction: it gives what is left and the minimum to keep.
## Good to know
- A withdrawal that leaves less than the minimum is accepted. The reserve is then labelled Below minimum.
- You cannot withdraw more than is left, or zero. Two withdrawals made at the same time cannot take more than is left together.
- A withdrawal cannot be edited or removed. A wrong one is shown as it was recorded.
- A disposal page opened before a withdrawal goes stale and must be reloaded.

## Purpose

Keep the quantity of a reserve sample traceable: each withdrawal records how much, why, for which reference, and what remained.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403. An unknown reserve returns 404.
- An account holding only the Admin role is refused (403). Admin plus a role listed here has exactly that role's authority.

## Layout

- Breadcrumbs (Reserve samples, the reserve, Withdraw), title "Withdraw", the introduction ("<left> <unit> is left; the minimum to keep is <minimum> <unit>. A withdrawal takes at most what is left and is kept in the reserve's custody with what is left after it."), the form and a **Cancel** / submit row. With JavaScript the form opens in the shared form dialog (medium).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record withdrawal** | Always | Analyst, Quality | Saves, shows "Withdrawal recorded: <left> <unit> left." and returns to the reserve record; refusals appear as an error summary (status 422) with your entries kept |
| **Cancel** | Always | Any | Returns to the reserve record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Quantity withdrawn | `ReserveCustody.quantity` | Decimal, 14 digits, 4 places, reserve's unit | Yes | More than zero and at most what is left |
| Purpose | `ReserveCustody.purpose` | An investigation / A complaint / A request of an authority / Another purpose, stated in the reason | Yes | Why it was taken |
| Reference | `ReserveCustody.reference` | Text, max 200 | No | Investigation, complaint or request ID |
| Reason | `ReserveCustody.reason`, `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the custody record and the event |

## Rules and hidden logic

- **Minimum to keep**: the minimum multiple times the quantity of one test set.
- **Left**: the quantity retained less every earlier withdrawal. Withdrawals are never subtracted from the retained quantity itself, which stays as recorded.
- **Checks under locks**: "Enter the quantity withdrawn, more than zero."; "Only <left> <unit> is left in reserve sample <id>."; a disposed reserve is refused ("Reserve sample <id> was disposed of; nothing more is recorded on it.").
- **Effect**: one custody record (kind Withdrawn, quantity, left afterwards, purpose, reference, reason, place at the time), the reserve's revision rises by 1, and event `reserve.withdrawn` (with whether what is left meets the minimum) is written, together.
- Not a signature: no PIN is asked.

## Related pages

- Reserve sample record (opened from here and returned to)
- [Reserve samples](/stability/reserves/)
