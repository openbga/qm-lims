---
title: Record stock count of a reagent lot
urls: laboratory:reagent_stock_count
views: laboratory.stock_views.reagent_stock_count
templates: ops/form.html
models: laboratory.ReagentLot, laboratory.StockItem, laboratory.StockEntry
reviewed: 2026-12-07
summary: Record what a count found of a reagent, standard or prepared solution lot. What you found becomes what is left, and the entry keeps the difference. The first count starts counting a lot's stock.
---

## Common tasks
### Record a count
1. Enter everything of the lot found in the laboratory, in all its containers, in [[Quantity found]].
2. Say in [[Why it was counted]] what prompted it, then select [[Record count]].
3. The lot record opens with the count in [[Stock]]; the entry shows the difference from what was left.
### Start counting a lot recorded without a quantity
1. Enter [[Quantity found]] and choose [[Unit the stock is counted in]].
2. From this count on, uses, preparations and counts change what is left. The unit cannot be changed later.
### Leave without recording
1. Select [[Cancel]] to return to the lot record. Nothing changes.
## Good to know
- If anything else was recorded for the lot since you opened the page, the count is refused. Check the latest entries and count again.
- A released lot found empty is recorded used up. A lot awaiting release with nothing left is refused: reject it instead.
- A lot that names a stock item starts counting only in a unit of the item's kind (mass, volume or units); another kind is refused.
- A count never starts at zero: record such a lot used up or reject it instead of starting its stock.
- A lot counted in units goes down only by uses and counts given in units. A count in another unit of the same kind is converted exactly.
## Purpose

Correct what is left of a lot to what was found, or start counting the stock of a lot that has no quantity, keeping the difference and why.

## Who can use it

- Sign-in required. Roles: Analyst, Reviewer or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority.
- The lot record offers **Record stock count**, under **More**, on any lot that is neither rejected nor used up; the server checks again on save.
- The page opens in the shared form dialog over the lot record; the page itself is the fallback without JavaScript.

## Layout

- Breadcrumbs (Reagents and standards, the lot, Record stock count), title "Record stock count of LOT", the introduction: for a counted lot "Record everything of LOT (NAME, lot NUMBER) found in the laboratory." with what is left and "What you found becomes what is left, and the entry keeps the difference with why the lot was counted."; for a lot not counted "Its stock is not counted yet. Record everything of LOT (NAME, lot NUMBER) found in the laboratory: from this count on, uses, preparations and counts change what is left."; then "A released lot found empty is recorded as used up; a lot awaiting release with nothing left is rejected instead."
- The form in one panel and a **Cancel** / **Record count** row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record count** | Always | Analyst, Reviewer, Quality; others receive 403 | Saves and opens the lot record with "Stock count recorded; X left." (or "Stock counted: X." for the first count), plus " Nothing is left: the lot is recorded as used up." when the count is zero; refusals appear as an error summary and your entries are kept (status 422) |
| **Cancel** | Always | Any | Returns to the lot record without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Quantity found | `StockEntry.balance` | Decimal, zero or more, up to 16 digits with 6 decimals | Yes | "Everything of this lot found in the laboratory, in all its containers." |
| Unit (Unit the stock is counted in for a lot not yet counted) | `StockEntry.unit`, `.entered_unit` | Choice | Yes | A counted lot offers the units of its own kind, starting at its stock unit. For a lot not counted every unit is offered and the one chosen becomes the unit its stock is counted in |
| Why it was counted | `StockEntry.note` | Text, max 2000 | Yes | For example the monthly stock count, or a container found broken |
| Expected position (hidden) | `StockEntry.position` | Integer | Yes | Number of the latest entry shown when the page opened (0 for none) |

## Rules and hidden logic

- **Refusals**: "Say why the lot was counted."; "The quantity found is zero or more."; "The lot is rejected: its stock is no longer counted."; "The lot is recorded as used up: nothing is left in stock."; "The stock of this lot changed since you opened this page. Check your count against the latest entries and record it again."; "Choose the unit the lot's stock is counted in from the list."; "Nothing found: record the lot used up, or reject it, instead of starting to count its stock."; "Lot X is counted in mL: give the quantity in µL, mL or L."; "Lot X is counted in mL: N unit is too small a quantity to count in it."; "Nothing is left of a lot awaiting release: reject it instead."; "Lot X: a quantity in stock has at most 13 digits before the decimal point."
- **Stale check**: the count is accepted only while the latest entry is the one the page showed; any use, preparation or count recorded meanwhile refuses it.
- **Effect**: in one transaction an entry of kind "Stock count" is added: its change is what you found minus what was left, its balance is what you found, with the quantity and unit as given (except on a first count, whose unit becomes the stock's). The audit event `reagent.stock_counted` is written with the entry and your reason. The lot's revision does not change.
- **Found empty**: a count of zero on a released lot records it used up in the same transaction (audit event `reagent.used_up`, reason "Nothing was found in a stock count: ..." with your reason).
- **Stock item**: a first count on a lot that names a stock item is refused when its unit is of another kind than the item's: "Stock item X is added up in mL: count the lot's stock in µL, mL or L." Later counts follow the stock's own unit.
- **First count**: sets the unit the stock is counted in for good. A lot recorded or prepared with a quantity already has its first entry.
- Not enforced by this page: how large a difference may be before it needs follow-up; the entry only keeps it.

## Related pages

- Reagent lot record (Cancel and success return here; its **Stock** section lists the entries)
- Record use
- Change stock reminder
- [Reagents and standards](/laboratory/reagents/)
