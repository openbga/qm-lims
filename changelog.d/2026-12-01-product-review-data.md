---
date: 2026-12-01
pr: 81
type: added
impact: high
title: Data for the periodic product review of a material
area: Trends
link: trending:product_review
---
Under **Trends**, **Product review** shows quality, auditors and administrators what the record holds for a material over a period: its lots received or decided in the period with their decisions, every result of those lots, and for each test the count of conforming results with the minimum, maximum, mean and standard deviation, beside its investigations, stability results, out-of-trend alerts, shelf-life conclusions, certificates and the new versions of its specifications, methods and sampling plans. **Export data** downloads it as one file of spreadsheet tables with a checksum for each, recorded in the audit trail with the purpose you state. Complaints, recalls, deviations and corrective actions stay in the quality system, and the page and the export say so.

## Technical notes

- New pages `trending:product_review` and `trending:product_review_export`, for the roles `admin`, `auditor` and `quality`; no migration and no setting.
- The package is a ZIP file of CSV tables (UTF-8 with a byte order mark), a `README.txt`, a `manifest.json` of schema `oq.product-review-data/1` and a `SHA256SUMS` list, read in one repeatable-read, read-only transaction. Each export writes the audit action `material.review_data_exported` on the material, with the period, the row counts, the package's name, size and SHA-256 and the purpose as its reason.
