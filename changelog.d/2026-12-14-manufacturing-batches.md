---
date: 2026-12-14
type: added
impact: high
title: Trace shipments back to material lots through manufacturing batches
area: Lots
link: quality:lot_list
---
Open **Manufacturing batches** from **Lots** to find a shipment's material lots, or use **Trace shipments** on a lot to follow it through batches to shipments. Quality staff record the manufacturer's document and version for each link. Corrections and withdrawals keep the previous evidence and the reason for each change.

On a batch, use **Columns** below **Material lots** and **Shipments** to save a separate layout for each table. Your account remembers both layouts across batches.

## Technical notes

Apply the new `manufacturing` migrations before use. The audit actions are `manufacturing.batch_recorded`, `manufacturing.link_recorded`, `manufacturing.link_corrected` and `manufacturing.link_withdrawn`.

Lot record exports include `material_links`, `manufacturing_batches` and `batch_shipments` for the selected lot. Manufacturing links leave signed QC evidence unchanged. These references are entered locally and do not initiate an exchange with an external system.
