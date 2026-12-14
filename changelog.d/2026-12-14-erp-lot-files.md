---
date: 2026-12-14
type: added
impact: high
title: Exchange lot receipts and signed QC decisions through local files
area: Lots
link: quality:lot_list
---
An analyst with command access can receive a lot from a goods receipt or production order file. The lot appears in **Lots** in quarantine, with the same checks and correction history as a receipt entered there. Quality staff can export its signed release or rejection with the original document reference.

## Technical notes

- `import_erp_lot` reads one `oq.erp-lot/1` JSON file. It refuses duplicate or conflicting document lines and records `erp.lot_imported` with the receipt.
- `export_erp_decision` checks the signed lot revision and evidence, records `erp.decision_prepared` and writes a new `oq.erp-decision/1` JSON file. Both commands require an active operator and a reason and record SHA-256 checksums.
- See `docs/erp-files.md` for access, file formats and retries. No migration or connection to an external system.
