---
date: 2026-12-14
type: added
impact: high
title: Reconfirm a supplier’s certificate against reviewed laboratory results
area: Suppliers
link: suppliers:list
---
Quality can set initial comparisons and lot or month intervals when recording a supplier qualification.
**Supplier comparisons** on the lot shows the stated and reviewed results side by side.
A due comparison blocks new reliance on the covered tests for that lot and later receipts until independent quality confirmation.

## Technical notes

- Apply supplier migrations 0005 and 0006. Existing qualifications have no interval. Both acceptance and proposal check all active comparisons for the supplier, material and test. A cancellation, correction or earlier receipt updates all affected counts together, even across overlapping qualifications.
- A failed comparison revokes the qualification in the same signature. Previous acceptances remain on file. A later fully tested lot must be confirmed before the hold lifts.
- When a requirement provider marks lines for individual containers, the comparison checks its sampling coverage and excludes supplementary composite tests on those lines. Without that evidence, the comparison stays on hold.
- Signed comparisons use `suppliers.comparison/1` evidence in the lot record. Product review adds `supplier-comparisons.csv` by signing date. **Reminders** lists elapsed month intervals.
- The demonstration adds lots RC-1 through RC-4 and a separate elapsed month interval for the second synthetic supplier.
