---
title: New stock item
urls: laboratory:stock_item_new
views: laboratory.stock_item_views.stock_item_new
templates: ops/form.html
models: laboratory.StockItem, core.AuditEvent
reviewed: 2026-12-08
summary: Add a reagent, reference standard, prepared solution or consumable you keep in stock, with the unit its stock is added up in and an optional reorder level. Analyst and quality roles only.
---

## Common tasks
### Add a stock item
1. Enter a [[Code]], a [[Name]], choose the [[Kind]] and the [[Unit the stock is added up in]].
2. Optionally enter a [[Reorder level]], [[Catalogue number]] and [[Note]].
3. Give a [[Reason]] and select [[Add stock item]]. The item's record opens.
### Leave without adding
1. Select [[Cancel]] to return to the Stock items list. Nothing is saved.
## Good to know
- The code and kind cannot be changed after the item is added, and the item cannot be deleted. Its unit changes only while no lot names it.
- Codes are unique; codes differing only in upper or lower case count as the same code.
- The reorder level is in the item's unit. Planning lists the item once what is in stock across its lots is at or below it.
- Adding the item records no lot. Name the item when you record each lot, or from a lot's page. A consumable's lots are recorded from the item with New consumable lot.

## Purpose

Adds a reagent, reference standard, prepared solution or consumable to the stock items, so that what is left of its lots can be added up against a reorder level.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority.
- The page opens in a form dialog over the list; the page itself is the fallback without JavaScript.

## Layout

- Breadcrumbs (Laboratory, Stock items, New stock item), title "New stock item", the introduction "A stock item is a reagent, reference standard, prepared solution or consumable you keep in stock, whatever the lot. Its code and kind cannot be changed after it is added. Name it when you record each of its lots, or from a lot's page; a consumable's lots are recorded from the item. What is left of its lots is then added up in its unit.", the form in one panel, and a **Cancel** / submit row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Add stock item** | Always | Analyst, Quality | Adds the item, shows "Stock item CODE added." and opens its record; refusals appear on the form and your entries are kept (status 422) |
| **Cancel** | Always | Analyst, Quality | Returns to Stock items without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Code | `StockItem.code` | Text, max 60, unique ignoring case | Yes | "The laboratory's code for it, for example RG-ACN-HPLC." |
| Name | `StockItem.name` | Text, max 160 | Yes | "For example acetonitrile, HPLC grade." |
| Kind | `StockItem.kind` | Reagent / Reference standard / Prepared solution / Consumable | Yes | "Its lots are of this kind: a prepared solution's lots are its preparations, and a consumable's lots are recorded from the item." |
| Unit the stock is added up in | `StockItem.unit` | Choice of the stock units (mg, g, kg, µL, mL, L, units) | Yes | "Lots counted in another unit of the same kind (mass, volume or units) are converted exactly. It no longer changes once a lot names the item." |
| Reorder level | `StockItem.reorder_level` | Decimal above zero, up to 22 digits with 9 decimals | No | "Optional, in the item's unit: planning lists the item once this much or less is in stock across its lots." |
| Catalogue number | `StockItem.catalogue_number` | Text, max 120 | No | "The supplier's catalogue or article number." |
| Note | `StockItem.note` | Text, max 2000 | No | "For example the usual supplier or pack size." |
| Reason | `AuditEvent.reason` | Text, max 2000 | Yes | Kept with the audit event |

## Rules and hidden logic

- **Refusals**: "Another stock item has this code." (also when someone adds the same code at the same moment); "The reorder level is above zero."; "Choose the kind from the list."; "Choose the unit from the list."; "Give the reason for adding the stock item."
- **Spaces** around the code, name, catalogue number and note are removed.
- **Immutable**: after it is added the code and kind never change and the item is never deleted (database trigger). The database also refuses a reorder level of zero or less.
- **Audit**: `stock_item.added` with the item's values and your reason. No signature applies.
- Not enforced by this page: nothing checks the item against any lot or supplier.

## Related pages

- [Stock items](/laboratory/stock-items/)
- Stock item record (opens after saving)
