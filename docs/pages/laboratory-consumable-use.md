---
title: Record use of a consumable lot
urls: laboratory:consumable_use
views: laboratory.consumable_views.consumable_use
templates: ops/form.html
models: laboratory.ConsumableLot, laboratory.ConsumableStockEntry, core.AuditEvent
reviewed: 2026-12-08
summary: Take a quantity out of the stock of a consumable lot, with what it was used for. Using the last of it records the lot used up. A lot past its expiry date is refused.
---

## Common tasks
### Record a quantity used
1. Enter the amount in [[Quantity used]] and check its unit; it starts as the unit the lot is counted in.
2. Say in [[What it was used for]] which test, batch or work took it, then select [[Record use]].
3. The lot record opens with the new entry in [[Stock]] and the quantity left.
### Use a different unit
1. Choose a unit of the same kind as the stock (mass, volume or units). It is converted exactly and the entry keeps the quantity as given.
### Leave without recording
1. Select [[Cancel]] to return to the lot record. Nothing changes.
## Good to know
- Using more than is left is refused. Record a stock count first if more is there.
- A lot past its expiry date is not used. Write off what is left instead.
- Using the last of the lot records it used up in the same step, with an audit event of its own.
- What it was used for is required. The entry keeps who took the quantity and when.

## Purpose

Reduce what is left of a consumable lot by a quantity used, and keep who took it, when and for what.

## Who can use it

- Sign-in required. Roles: Analyst, Reviewer or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority.
- The lot record offers **Record use** only on a lot not used up and not past its expiry date. The server checks again on save. Opened or submitted for a lot already used up, the page returns to the lot record with "The lot is recorded as used up: nothing is left in stock."; for a lot past its expiry date, with "Past its expiry date: the lot is not used. Write off what is left."
- The page opens in the shared form dialog over the lot record; the page itself is the fallback without JavaScript.

## Layout

- Breadcrumbs (Consumables, the lot, Record use), title "Record use of LOT", the introduction "Record a quantity of LOT (NAME) taken out of stock, with what it was used for. 500 units is left. A quantity given in another unit of the same kind is converted, and using the last of it records the lot used up. A lot past its expiry date is not used."
- The form in one panel and a **Cancel** / **Record use** row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record use** | Always | Analyst, Reviewer, Quality; others receive 403 | Saves and opens the lot record with "Use recorded; X left." and, when nothing is left, " Nothing is left: the lot is recorded as used up."; refusals appear as an error summary and your entries are kept (status 422) |
| **Cancel** | Always | Any | Returns to the lot record without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Quantity used | `ConsumableStockEntry.entered_quantity` | Decimal above zero, up to 16 digits with 6 decimals | Yes | The amount taken out |
| Unit | `ConsumableStockEntry.entered_unit` | Choice | Yes | Starts as the unit the lot is counted in; offers the units of the same kind (mass, volume or units) |
| What it was used for | `ConsumableStockEntry.note` | Text, max 2000 | Yes | "For example the test, the batch of tests or the work." |

## Rules and hidden logic

- **Refusals**: "Say what the quantity was used for."; "The quantity used is above zero."; "Lot X is past its expiry date (DATE): it is not used. Write off what is left."; "The lot is recorded as used up: nothing is left in stock."; "Lot X is counted in mL: give the quantity in µL, mL or L." (a unit of another kind; no density is assumed); "Lot X is counted in mL: N unit is too small a quantity to count in it." (more than 9 decimals in the lot's unit); "Only 12 units of lot X is left in stock. Record a stock count first if more is there."; "A quantity has at most 10 digits before the decimal point and 6 after it."
- **Units**: only units of the same kind convert, exactly, by a power of ten.
- **Effect**: in one transaction a stock entry of kind Used is added (negative change, the balance after it, the quantity as given and its unit) and the audit event `consumable.used` is written with the entry and your reason. The lot is locked meanwhile, so two uses at once cannot take more than is left.
- **Emptied lot**: when the balance reaches zero the lot is recorded used up in the same transaction, in your name, with the audit event `consumable.used_up` (reason "Nothing is left in stock.").
- Not enforced by this page: that the use is also recorded where the work was done.

## Related pages

- Consumable lot record (Cancel and success return here)
- Record stock count, Write off
- [Consumables](/laboratory/consumables/)
