---
title: Write off a consumable lot
urls: laboratory:consumable_write_off
views: laboratory.consumable_views.consumable_write_off
templates: ops/form.html
models: laboratory.ConsumableLot, laboratory.ConsumableStockEntry, core.AuditEvent
reviewed: 2026-12-08
summary: Write off what is left of a consumable lot that is past its expiry date, damaged or recalled, with the reason. What is left becomes zero and the lot is recorded as used up. Analyst and quality roles only.
---

## Common tasks
### Write off a lot
1. Say in [[Reason]] why, for example past its expiry date, then select [[Write off]].
2. The lot record opens, recorded as used up, with the write-off in [[Stock]].
### Leave without writing off
1. Select [[Cancel]] to return to the lot record. Nothing changes.
## Good to know
- The whole of what is left is written off. To remove only part, record a use or a stock count instead.
- The lot is recorded used up and takes no more entries. A write-off cannot be undone.
- If anything else was recorded for the lot since you opened the page, the write-off is refused. Open the lot again.
- The write-off keeps the quantity and your reason in the lot's stock and audit history.

## Purpose

Take the rest of a consumable lot out of stock when it cannot be used, keeping what was written off and why.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403, including Reviewer.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority.
- The lot record offers **Write off** on a lot not used up; the server checks again on save. Opened for a lot already used up, the page returns to the lot record with "The lot is recorded as used up: nothing is left in stock."
- The page opens in the shared form dialog over the lot record; the page itself is the fallback without JavaScript.

## Layout

- Breadcrumbs (Consumables, the lot, Write off), title "Write off LOT", the introduction "Write off what is left of LOT (NAME): 500 units. Use it for a lot past its expiry date, damaged or recalled. What is left becomes zero and the lot is recorded as used up; the entry keeps the reason."
- The form in one panel and a **Cancel** / **Write off** row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Write off** | Always | Analyst, Quality; others receive 403 | Saves and opens the lot record with "X of LOT written off; the lot is recorded as used up."; refusals appear as an error summary and your entry is kept (status 422) |
| **Cancel** | Always | Any | Returns to the lot record without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | `ConsumableStockEntry.note` | Text, max 2000 | Yes | "For example past its expiry date, damaged packaging or a supplier recall." |
| Expected position (hidden) | `ConsumableStockEntry.position` | Integer | Yes | Number of the latest entry shown when the page opened |

## Rules and hidden logic

- **Refusals**: "Give the reason for writing the lot off."; "The stock of this lot changed since you opened this page. Check your entry against the latest entries and record it again."; "The lot is recorded as used up: nothing is left in stock."
- **Effect**: in one transaction an entry of kind Written off is added (change is minus what was left, balance zero) and the audit event `consumable.written_off` is written with the entry and your reason. The lot is then recorded used up in your name, with the audit event `consumable.used_up` (reason "Written off: ..." with your reason), and its revision rises by 1.
- **After it**: the lot no longer counts toward the consumable's stock and its state reads Written off.
- Not enforced by this page: how a written-off lot is disposed of.

## Related pages

- Consumable lot record (Cancel and success return here)
- Record use, Record stock count
- [Consumables](/laboratory/consumables/)
