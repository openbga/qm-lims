---
date: 2026-12-07
type: added
impact: high
title: Count what is left in stock of each reagent, standard and solution lot
area: Laboratory
link: laboratory:reagent_list
pr: 119
---
A reagent, reference standard or prepared solution lot can be recorded with its **Quantity received** or **Quantity prepared**, and an older lot starts with **Record stock count**. **Record use** on the lot's page takes a quantity used out of stock, a preparation takes the quantity of each lot it lists, and the lot's **Stock** section keeps every entry. A lot with nothing left is recorded as used up, what is left is written off when a lot is used up or rejected, and a lot at or below its stock reminder level shows as **Low in stock** in the Reagents list and under **Reminders**.

## Technical notes
- Migration `laboratory.0014_reagent_stock` adds the append-only `StockEntry` records and `ReagentLot.stock_reminder`. Existing lots have no stock entry: their stock is not counted until a first stock count. A database trigger keeps each lot's entries in order and in one unit, each balance the previous one plus its change, and a check constraint keeps every balance at zero or above.
- Audit actions `reagent.stock_used`, `reagent.stock_counted` and `reagent.stock_reminder`; the events `reagent.received`, `reagent.prepared`, `reagent.used_up` and `reagent.rejected` carry the stock entry they wrote. A lot recorded used up because nothing is left has its own `reagent.used_up` event, and a signed rejection records its write-off as `reagent.stock_written_off`.
- A quantity recorded as used counts as a use of the lot: such a lot is rejected only with a quality person's signature.
- New reminder kind `stock` ("Low stock", also a choice of the Kind filter) on the Reminders page and status filter `low_stock` on the Reagents list.
