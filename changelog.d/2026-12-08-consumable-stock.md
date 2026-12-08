---
date: 2026-12-08
type: added
impact: high
title: Keep consumables such as vials, filters and pipette tips in stock
area: Laboratory
link: laboratory:consumable_list
pr: 126
---
A stock item can now be a **Consumable**. Each lot received is recorded from the new **Consumables** list or the consumable's page with the quantity received, the supplier's lot number and an optional expiry date, then goes down by **Record use**, is set again by **Record stock count** and ends with **Write off**; it needs no release and is not used after its expiry date. What is left of the lots not past their expiry date is added up against the consumable's reorder level, and the **Reminders** page lists lots that expire soon.

## Technical notes
- Migration `laboratory.0016_consumable_lots` adds the `consumable` stock item kind and the tables `ConsumableLot` and `ConsumableStockEntry`, with database guards: a lot is a lot of a consumable item, is never deleted and only its used-up columns change, once; stock entries are append-only and follow each other; the stock item guard now keeps the unit of an item that a consumable lot names.
- A lot's identifier is the item's code and a number never reused among its lots (`CN-VIAL-3`).
- Audit actions: `consumable.received`, `consumable.used`, `consumable.counted`, `consumable.written_off` and `consumable.used_up`.
- The `stock-items` lookup no longer offers consumables (reagent lots never name one); the new `consumable-items` lookup does. Planning reminders gain the kind `consumable`.
