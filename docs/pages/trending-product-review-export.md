---
title: Export review data
urls: trending:product_review_export
views: trending.views.product_review_export
templates: trending/product_review_export.html
models: catalog.Material, core.AuditEvent, suppliers.Reconfirmation, stability.Protocol, stability.Study, stability.ProductionFacts, stability.NoProduction, quality.Lot
reviewed: 2026-12-16
summary: Download the data of a product review of one material and period as one ZIP package of CSV files, to take into the laboratory's periodic review. Exporting changes nothing and is recorded in the material's audit trail.
---

## Common tasks

### Download the review data

1. Check [[What the export holds]] for the material, the period and the files.
2. Say why you export it in [[Purpose of the export]], for example the annual product review of 2026.
3. Select [[Download the data]]. The ZIP file downloads.

### Check a downloaded copy

1. Unzip the package and open README.txt for the files and conventions.
2. In the folder, run `sha256sum -c SHA256SUMS`. Every line must end in OK.

## Good to know

- Only quality, auditor and admin can export, because the package names who recorded and reviewed each result and is recorded in the audit trail.
- A purpose is required. Without one the form is shown again with the error and nothing is recorded.
- Each export is recorded on the material with your name, the period, the purpose and the package's SHA-256.
- The CSV files are UTF-8 with a byte order mark and hold values exactly as recorded. Text that a spreadsheet could run as a formula is made plain text.
- The package supports the review. It is not the review, and it lists what the quality system holds instead.

## Purpose

Downloads the data of the product review for one material and period as a single ZIP package. Exporting changes nothing in the record; it adds one audit event on the material.

## Who can use it

- Sign-in required. Roles that can open the page and download: **admin**, **auditor** and **quality**. Others receive 403, on a GET and on a POST.
- The role is checked again when the package is built and when the export is recorded.
- The page opens in the shared form dialog from **Export data** on Product review; opened directly it is a page.

## Layout

- **Header**: breadcrumbs "Trends › Product review › Export review data", the title "Export review data" and the line "One file holding the data of the review, to take into the laboratory's periodic product review. Exporting changes nothing in the record."
- **What the export holds** panel: the facts Material, Period and Lots in the review, then a table of File (with its title beneath) and Rows.
- **The package** panel: what the ZIP file contains: one CSV file for each table above, README.txt, and manifest.json with SHA256SUMS; and that the data supports the review but is not the review.
- **Form**: Purpose of the export, then **Cancel** and **Download the data**, with the note "The export is recorded in the material's audit trail with your name, the period, the purpose and the package's SHA-256." Errors appear above the form.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Download the data** | Always | Admin, auditor, quality | Builds the package and downloads it as `<material code>-review-<start>-<end>.zip`; records the export |
| **Cancel** | Always | Any viewer | Returns to Product review with the same material and period, without exporting |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Material, From, To (address) | `Material.pk` | Query values | Yes for the material | Carried from Product review; the period defaults as there |
| Purpose of the export | `AuditEvent.reason` | Text, max 500 | Yes | Why the data is exported (help: "For example the annual product review of 2026. It is kept with the export in the material's audit trail."). Printed in README.txt and manifest.json |
| Period | — | Date range | — | First and last days in the laboratory’s date format, as on Product review |
| Lots in the review | `Lot.pk` | Count | — | Lots of the material received or decided in the period |
| Files and Rows | — | Text, count | — | What the package would hold if made now |

## Rules and hidden logic

- **Additional testing** includes events opened or concluded in the period, even for lots released earlier. Each row names the lot, AT-n record, reason, event number, sample, origin, opening time, state, comparison, signing reason, assessment or explanation and conclusion time. Match the record to `results.csv` for test details. These tests stay out of the release statistics.

- The preview uses the laboratory’s number format for lot and row counts. The download keeps dates in YYYY-MM-DD and counts without digit grouping.

- **Supplier comparisons.** The package includes `supplier-comparisons.csv` with a row per compared result signed in the selected period for this material, even if receipt fell outside it. Both confirmed and failed comparisons include the lot, supplier, qualification, certificate, sample, results and their specification outcomes, signer, time and reason. **Lab minus supplier** holds the signed difference when available. New comparisons keep an estimated result as shown and leave the difference blank.

- **stability-enrolment.csv** gives the current position for every manufacture year touched by the period. A study that started before recorded manufacture appears with an explanation and does not count. Each row identifies the protocol, packaging and yearly count, the study and lot states, time zero, any late start or additional reason and whether the study counts. A line without studies gets one row. Repeated counts refer to the entire line. The synthetic demonstration year is labelled separately. Confirmations include the reason for no production.
- **Package**: a ZIP with one folder holding lots.csv, results.csv, results-by-test.csv, supplier-results.csv, supplier-comparisons.csv, investigations.csv, stability-results.csv, stability-enrolment.csv, trend-alerts.csv, shelf-life.csv, stability-reports.csv, changes.csv, certificates.csv, impact-assessments.csv, reassessments.csv and additional-testing.csv, then README.txt, manifest.json and SHA256SUMS. The folder is named from the material code and the period.
- **Nonconformance columns**: investigations.csv and impact-assessments.csv end with Nonconformance (quality system and number), Nonconformance link and Why no nonconformance is needed (the reason the signed conclusion gives). A reference typed by hand reads as its quality system and number. A nonconformance requested in OpenBGA Lab Ops reads "OpenBGA Lab Ops" with the number returned and its link, or with the state of the request while there is no number: "waiting for delivery", "delivery stopped" or "request cancelled". Once concluded, the columns give what the signed conclusion kept; where it kept a waiting request, the text ends "kept by the signed conclusion", or "delivered after the signed conclusion" once the number has come back. Empty when there is none.
- **Contents and counts**: the lots, periods and statistics are those of Product review. CSV is UTF-8 with a byte order mark, comma separated with one header row, dates and times local to the deployment time zone (times to the minute), results, limits and values with every digit, and less-than results keeping their sign (for example <10).
- **Read once**: the data is read in one read-only snapshot. A change saved while the package is built is not in it.
- **Redirect**: a missing or unknown material, or an invalid or too long period, redirects to Product review with the error "Choose a material and a period of at most 1,096 days before exporting." and nothing is recorded.
- **Validations**: an empty purpose shows "This field is required." with status 422 and records nothing; more than 500 characters is refused the same way. A period error found when building shows "The data could not be exported: ..." above the form, also with status 422.
- **Audit**: each export adds the event `material.review_data_exported` on the material, with the purpose as its reason and the export ID, period, file name, the package's SHA-256 and size, and the row count of each file. It is written after the package is built and before it is returned, so a download always has an event. No other record changes.
- **Response**: the download is `application/zip` with `no-store, private` caching.

## Related pages

- Product review (**Cancel** and the redirects return there)
