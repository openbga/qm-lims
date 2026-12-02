---
date: 2026-12-02
type: added
impact: high
title: Record and review the identification of isolates from monitoring samples
area: Monitoring
link: monitoring:isolate_list
pr: 99
---
On a monitoring sample whose count shows growth, an analyst now records each colony picked for identification with **Record isolate**, then what it was identified as with **Record identification**: the species, the genus only, the Gram stain and cell form only, or not identified with the reason, with the method, the day of the result and the contract laboratory where one identified it. A reviewer who recorded neither the isolate nor the identification signs **Review identification**; a later identification replaces the current one with a reason and the earlier one is kept. The new **Isolates** list under **Monitoring** filters by state, level, cell form, area and period and finds an organism, and an excursion investigation is concluded only once the isolates of its samples have a reviewed identification.

## Technical notes

- Migrations `monitoring.0007` (tables `Isolate` and `Identification`) and `monitoring.0008` (database guards): isolates are taken only from a count in CFU whose current reading shows growth and never change except their revision; identifications are never deleted and change only by their review, never once replaced; a count an isolate was taken from is not corrected to no growth; an investigation is not concluded while an isolate of a sample it covers has no reviewed identification. See `docs/operations.md`.
- New pages `monitoring:isolate_list`, `monitoring:isolate_new`, `monitoring:isolate_detail`, `monitoring:identification_record` and `monitoring:identification_review`. New audit actions `monitoring_isolate.recorded` and `monitoring_isolate.identification_recorded`; the review is signed with the meaning `reviewed` and frozen as `oq.isolate-identification/1`.
- The frozen content of a concluded excursion investigation moves to `oq.excursion-investigation/3`, which adds `isolates` (each isolate of the covered samples with its identification and that identification's hash). Content signed before keeps version 2.
