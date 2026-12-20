---
title: Stock items
urls: laboratory:stock_item_list
views: laboratory.stock_item_views.stock_item_list
templates: ops/list.html
models: laboratory.StockItem, laboratory.ReagentLot, laboratory.StockEntry, laboratory.ConsumableLot
reviewed: 2026-12-20
summary: The reagents, reference standards, prepared solutions and consumables kept in stock, whatever the lot, with what is in stock across their lots against the reorder level. Find an item to reorder or add a new one.
---

## Common tasks
### Find the items to reorder
1. Choose [[To reorder (at or below the reorder level)]] in [[Status]] and select [[Apply]].
2. Select a code to open the item and see which lots make up its stock.
### Find a stock item
1. Type a code, name or catalogue number in [[Search]] and select [[Apply]].
2. Select a code to open the stock item.
### Add a stock item
1. Select [[New stock item]]. It shows to the analyst and quality roles.
2. Fill in the form on that page. Then name the item when you record each of its lots.
## Good to know
- In stock adds up released lots and lots awaiting release, within their last day of use and counted. A consumable adds up its lots not used up and not past their expiry date.
- Stock is added up in the item's unit; lots counted in another unit of the same kind are converted exactly.
- An item with no reorder level is never listed to reorder here or on Reminders.
- Reordering happens outside the system. Record the new lot when it arrives, naming the item.

## Purpose

Register of the reagents, reference standards, prepared solutions and consumables the laboratory keeps in stock, whatever the lot, with what is in stock of each across its lots and its reorder level.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- **New stock item** is shown to Analyst and Quality; the server refuses everyone else with 403.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action button, and the server refuses every action (403). Admin plus a role that records keeps that role's actions.

## Layout

- **Section tabs**: Overview, Equipment, Calibrations, Qualifications, Training, Reagents and standards, Stock items, Consumables, Contract laboratories, Resource use. The current page is highlighted.
- **Header**: title "Stock items" and a **New stock item** button for Analyst and Quality. The introduction: "The reagents, reference standards, prepared solutions and consumables kept in stock, whatever the lot, with what is in stock across their lots and the reorder level. In stock adds up what is left of the item's lots neither rejected nor used up and within their last day of use: the released lots and the lots awaiting release. A consumable's lots count until their expiry date."
- **Toolbar**: **Search** and **Status** (All, To reorder (at or below the reorder level), No reorder level), with **Apply** and **Clear all**. Filters and sort live in the address.
- **Table**: Code (links to the record, with the name under it), Kind, In stock, Reorder level, Lots added. Sort by Code (default). In stock is the total in the item's unit, for example "0.45 L"; the item's record shows how much of it is released and how much awaits release. At or below the reorder level it shows the warning label Reorder.
- **Footer**: "Showing x–y of N", rows per page and a pager.
- **Empty state**: "No records yet": "Add the reagents, standards, solutions and consumables you keep in stock, then name the item when you record each lot." with **New stock item** for Analyst and Quality.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New stock item** | Your role can record | Analyst, Quality | Opens the New stock item form |
| Code link | Always | Any reader | Opens the stock item record |
| **Apply** / **Clear all** | Always / when a filter is set | Any reader | Reloads the list with or without the filter |
| Column headers, pager | Always | Any reader | Sorts or pages over the whole list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, max 100 | No | Matches `StockItem.code`, `.name` or `.catalogue_number`, case-insensitive "contains" |
| Status | — | Choice | No | To reorder: a reorder level is set and what is in stock is at or below it. No reorder level: none is set |
| Code / name | `StockItem.code`, `.name` | Text | — | The laboratory's code, with the name under it |
| Kind | `StockItem.kind` | Reagent, Reference standard, Prepared solution or Consumable | — | The kind of lot the item stands for |
| In stock | `ReagentLot` or `ConsumableLot` stock | Decimal with the item's unit | — | What is left of the item's lots that are added up, in the item's unit |
| Reorder level | `StockItem.reorder_level` | Decimal with the item's unit | — | Blank when none is set |
| Lots added | — | Count | — | How many lots are added up into In stock |

## Rules and hidden logic

- **What is added**: lots naming the item that are neither rejected nor used up, released or awaiting release, not past their last day of use and whose stock is counted, each converted exactly to the item's unit. A lot counted in a unit of another kind, or a culture medium with a failed check of it in use in force, is not added. For a consumable, the lots it adds up are its consumable lots not used up and not past their expiry date; they need no release. The item's record says why each lot is or is not added.
- **To reorder**: the item has a reorder level and In stock is at or below it. It is the same rule as the Reminders kind "Stock to reorder" and the queue on the laboratory overview.
- **Order**: by code unless you sort; unknown sort keys fall back to the default.
- Not enforced by this page: nothing is ordered or sent; the list only shows the position.

## Related pages

- [Laboratory operations](/laboratory/)
- [New stock item](/laboratory/stock-items/new/)
- [Reagents and standards](/laboratory/reagents/)
- [Consumables](/laboratory/consumables/)
- [Reminders](/planning/reminders/)
- Stock item record
