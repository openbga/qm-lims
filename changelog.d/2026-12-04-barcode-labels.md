---
date: 2026-12-04
type: added
impact: high
title: Print labels with a QR code for samples, reagent lots, locations and equipment, and scan them to open the record
area: Whole application
link: labels:scan
pr: 114
---
**Print label** on the record page of a lot sample, a reserve sample, a reagent or standard lot, a storage location or an instrument opens its label, sized for the laboratory's label printer: a QR code holding the identifier printed beside it, and what the record says now, such as the containers sampled, when and by whom, a reagent's opening, expiry and storage, or an instrument's calibration due date. Under **Scan**, scanning a label or typing an identifier opens its record.

## Technical notes
- New app `labels` without models or migrations. `GET /labels/<kind>/<pk>/` (`labels:label`, kinds `sample`, `reserve`, `location`, `reagent`, `equipment`) returns `application/pdf` inline, `Cache-Control: no-store, private`; `GET /scan/?code=` (`labels:scan`) redirects to the one record that has the identifier. Both are for the roles that read laboratory records and record no audit event.
- New setting `LABEL_SIZE` (default `57x32`, width x height in millimetres, landscape, 30-150 by 15-100); `manage.py check` reports `labels.E001` for another value. A label whose text does not fit the stock even in the smallest text (a sample's long list of containers is first shortened to a count), or whose QR modules would print under 0.25 mm, is refused with a message on the record page, as are a renderer failure and an invalid `LABEL_SIZE`.
- QR codes (ISO/IEC 18004, error correction level M) are drawn with segno, already a dependency; labels are laid out by WeasyPrint through `reporting.render.render_document`, which loads only the vendored font.
