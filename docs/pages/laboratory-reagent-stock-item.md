---
title: Set or change the stock item of a reagent lot
urls: laboratory:reagent_stock_item
views: laboratory.stock_item_views.reagent_stock_item
templates: ops/form.html
models: laboratory.ReagentLot, laboratory.StockItem, core.AuditEvent
reviewed: 2026-12-08
summary: Name, change or remove the stock item a reagent, standard or prepared solution lot is a lot of, so what is left of it is added up with the item's other lots.
---

## Common tasks
### Name the stock item of a lot
1. Choose the item in [[Stock item]].
2. Select [[Save stock item]]. The lot record opens and shows the item.
### Change or remove the stock item
1. Choose another item in [[Stock item]], or empty it to remove the item.
2. Give the [[Reason]] and select [[Save stock item]].
### Leave without saving
1. Select [[Cancel]] to return to the lot record. Nothing changes.
## Good to know
- The stock item must be of the lot's own kind. Consumables are not offered: their lots are recorded as consumable lots. A lot whose stock is counted needs an item added up in a unit of the same kind.
- A reason is needed only to change or remove the item the lot names, not to name one first.
- Only a lot that is neither rejected nor used up can change its stock item.
- Saving the item the lot already names is refused.

## Purpose

Say which stock item a lot is a lot of, so that what is left of it counts toward the item's stock and reorder level.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority.
- The lot record offers **Set stock item** (**Change stock item** when the lot names one), under **More**, on a lot neither rejected nor used up; the server checks again on save. Opened for a rejected or used-up lot, the page returns to the lot record with "The lot is rejected or used up: its stock item no longer changes."
- The page opens in a small form dialog over the lot record; the page itself is the fallback without JavaScript.

## Layout

- Breadcrumbs (Reagents and standards, the lot, Set stock item or Change stock item), title "Set stock item of LOT" or "Change stock item of LOT", the introduction (starting "It is a lot of CODE (NAME)." when the lot names an item) "What is left of LOT (NAME, lot NUMBER) is added up with the other lots of the stock item it names, against the item's reorder level. The item is of the lot's kind, and a lot whose stock is counted names an item added up in a unit of the same kind."
- The form in one panel and a **Cancel** / **Save stock item** row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Save stock item** | Always | Analyst, Quality; others receive 403 | Saves and opens the lot record with "Lot LOT is a lot of CODE." or "Lot LOT names no stock item."; refusals appear as an error summary and your entries are kept (status 422) |
| **Cancel** | Always | Analyst, Quality | Returns to the lot record without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Stock item | `ReagentLot.item` | Search of stock items (code, name, catalogue number) | No | "Of the lot's kind. Leave empty for none: the lot is then added up with no item." Starts as the item now named |
| Reason | `AuditEvent.reason` | Text, max 2000 | Only to change or remove the item | "Needed to change or remove the item the lot names." |
| Expected revision (hidden) | `ReagentLot.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Refusals**: "This lot changed since you opened it. Review it and try again."; "The lot is rejected: its stock is no longer counted."; "The lot is recorded as used up: nothing is left in stock."; "The lot already names this stock item."; "The lot names no stock item."; "Give the reason for changing the lot's stock item."; "Stock item X is a reagent: choose a stock item of the lot's own kind." (kind in lower case); "Stock item X is added up in mL: count the lot's stock in µL, mL or L."
- **Effect**: in one transaction the lot's stock item is stored, the lot's revision rises by 1 and the audit event `reagent.stock_item` is written with the lot before and after, the item's code and your reason. The lot and the item are locked while it is saved. The database also refuses a stock item of another kind than the lot, and a change on a rejected or used-up lot.
- Not enforced by this page: no signature is taken.

## Related pages

- Reagent lot record (Cancel and success return here)
- [Stock items](/laboratory/stock-items/)
- Stock item record
