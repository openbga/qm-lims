---
date: 2026-12-14
type: added
impact: high
title: Track yearly stability enrolment by packaging type
area: Stability
link: stability:overview
---
A protocol can set yearly lot counts for each primary packaging type, approved by a different quality person. **New study** offers the selected protocol’s packaging types. **Stability studies** shows each type and any reason for an additional study under the container closure. Quality records **Production facts** on each lot, including after release. A study that started before the recorded manufacture date or year stays visible with a reason and does not count. Open **Yearly enrolment due** in **Stability** to find candidate lots and start a study, or check the yearly summary in **Product review**.

## Technical notes

- Apply `stability.0010_ongoing_stability` and `stability.0011_year_bounds`. The second keeps both year constraints identical after a PostgreSQL backup and restore. Existing protocols retain their original content digests and have no yearly rule. A new protocol version can add a rule. Ordinary studies retain the existing uniqueness check. Yearly programmes allow repeated studies of a lot in the same closure, so restoring the old constraint after those starts can fail.
- Production records and confirmations are append-only. Unsigned audit actions are `stability.production_recorded`, `stability.production_corrected` and `stability.no_production_confirmed`. The synthetic demonstration uses `demo.stability_year` to label a prior year while keeping real approval and signing times.
- Lot record exports include the production history. Product review packages add `stability-enrolment.csv`. It shows whole manufacture years touched by the period and repeats each line's distinct lot count on its study rows.
