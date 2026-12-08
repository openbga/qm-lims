---
title: Record stock count of a consumable lot
urls: laboratory:consumable_count
views: laboratory.consumable_views.consumable_count
templates: ops/form.html
models: laboratory.ConsumableLot, laboratory.ConsumableStockEntry, core.AuditEvent
reviewed: 2026-12-08
summary: Record what a count found of a consumable lot. What you found becomes what is left, and the entry keeps the difference and why. A lot found empty is recorded used up.
---

## Common tasks
### Record a count
1. Enter everything of the lot found in the laboratory in [[Quantity found]].
2. Say in [[Why it was counted]] what prompted it, then select [[Record count]].
3. The lot record opens with the count in [[Stock]]; the entry shows the difference from what was left.
### Record that nothing was found
1. Enter 0 in [[Quantity found]] and say why. The lot is recorded used up.
### Leave without recording
1. Select [[Cancel]] to return to the lot record. Nothing changes.
## Good to know
- If anything else was recorded for the lot since you opened the page, the count is refused. Check the latest entries and count again.
- A count in another unit of the same kind is converted exactly. The lot stays counted in the unit it was received in.
- A count is allowed on a lot past its expiry date, so what is left can be corrected before it is written off.
- A lot found empty is recorded used up, and takes no more entries.

## Purpose

Correct what is left of a consumable lot to what was found, keeping the difference and why.

## Who can use it

- Sign-in required. Roles: Analyst, Reviewer or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority.
- The lot record offers **Record stock count**, under **More**, on a lot not used up; the server checks again on save. Opened for a lot already used up, the page returns to the lot record with "The lot is recorded as used up: nothing is left in stock."
- The page opens in the shared form dialog over the lot record; the page itself is the fallback without JavaScript.

## Layout

- Breadcrumbs (Consumables, the lot, Record stock count), title "Record stock count of LOT", the introduction "Record everything of LOT (NAME) found in the laboratory. 500 units is left in stock. What you found becomes what is left, and the entry keeps the difference with why the lot was counted. A lot found empty is recorded as used up."
- The form in one panel and a **Cancel** / **Record count** row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record count** | Always | Analyst, Reviewer, Quality; others receive 403 | Saves and opens the lot record with "Stock count recorded; X left." and, when zero, " Nothing is left: the lot is recorded as used up."; refusals appear as an error summary and your entries are kept (status 422) |
| **Cancel** | Always | Any | Returns to the lot record without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Quantity found | `ConsumableStockEntry.balance` | Decimal, zero or more, up to 16 digits with 6 decimals | Yes | Everything of this lot found in the laboratory |
| Unit | `ConsumableStockEntry.entered_unit` | Choice | Yes | Starts as the unit the lot is counted in; offers the units of the same kind |
| Why it was counted | `ConsumableStockEntry.note` | Text, max 2000 | Yes | For example the monthly stock count, or a box found damaged |
| Expected position (hidden) | `ConsumableStockEntry.position` | Integer | Yes | Number of the latest entry shown when the page opened |

## Rules and hidden logic

- **Refusals**: "Say why the lot was counted."; "The quantity found is zero or more."; "The stock of this lot changed since you opened this page. Check your entry against the latest entries and record it again."; "The lot is recorded as used up: nothing is left in stock."; "Lot X is counted in mL: give the quantity in µL, mL or L."; "Lot X is counted in mL: N unit is too small a quantity to count in it."; "A quantity has at most 10 digits before the decimal point and 6 after it."
- **Stale check**: the count is accepted only while the latest entry is the one the page showed.
- **Effect**: in one transaction an entry of kind Stock count is added: its change is what you found minus what was left, its balance is what you found, with the quantity and unit as given. The audit event `consumable.counted` is written with the entry and your reason.
- **Found empty**: a count of zero records the lot used up in the same transaction (audit event `consumable.used_up`, reason "Nothing was found in a stock count: ..." with your reason).
- Not enforced by this page: how large a difference may be before it needs follow-up; the entry only keeps it.

## Related pages

- Consumable lot record (Cancel and success return here)
- Record use, Write off
- [Consumables](/laboratory/consumables/)
