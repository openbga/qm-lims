---
date: 2026-12-07
type: added
impact: high
title: Add up a reagent's stock across its lots and see when to reorder
area: Laboratory
link: laboratory:stock_item_list
pr: 121
---
**Stock items** under Laboratory list the reagents, reference standards and prepared solutions kept in stock, each with a reorder level. A lot names its stock item when it is recorded (**New lot** on the item's page starts the form from it) or later with **Set stock item** on the lot's page. The item's page adds up what is left of its released lots and its lots awaiting release in its unit, and an item at or below its reorder level shows **Reorder** in the list, on the laboratory overview and under **Reminders**.

## Technical notes
- Migration `laboratory.0015_stock_items` adds `StockItem` and the optional `ReagentLot.item`; existing lots name no item. Database triggers keep a stock item's code and kind, change its unit only while no lot names it, never delete it, require a lot's item to be of the lot's kind, and change the item of a lot only while the lot is neither rejected nor used up.
- Audit actions `stock_item.added`, `stock_item.changed` and `reagent.stock_item` (a lot naming, changing or clearing its item, which advances the lot's revision).
- New reminder kind `reorder` ("Stock to reorder", also a choice of the Kind filter) on the Reminders page, status filters `reorder` and `no_level` on the Stock items list, and the lookup `stock-items`.
