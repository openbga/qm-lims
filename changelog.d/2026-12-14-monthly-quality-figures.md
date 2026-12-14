---
date: 2026-12-14
type: added
impact: high
title: Check investigation waits and calibration deadlines by month
area: Planning
link: planning:quality_figures
pr: 181
---
In **Lots and investigations**, compare how long cases took to conclude and how many were still open beyond the threshold at the end of each period. Check whether equipment passed calibration again or left service by its deadline. The monthly lines and table cover every figure. Select a count to open its records.

## Technical notes

For two accepted passes at the same instant, the higher calibration ID comes later, as on the equipment record. The demo reset adds six months of calibration deadlines and labels synthetic investigation and threshold dates separately from actual signature times.

Period reports now look up evidence for records with a matching signature, failing submission or labelled day in the requested dates. Core migrations `0009` and `0010` build `core_signature_signed_idx` for signature dates and `core_audit_scenario_idx` for demo markers. Each builds one index concurrently in a separate non-atomic migration. If interrupted, check the migration history and index validity. Ask the database administrator to remove an invalid index from the failed build or reconcile a valid but unrecorded build before retrying `migrate`.
