---
date: 2026-12-11
type: added
impact: high
title: A quality dashboard of the decisions, approvals and investigations waiting for quality
area: Dashboard
link: quality:quality_dashboard
pr: 146
---
Quality staff now have a **Quality** tab on the home page, which opens first for them unless they last chose another tab. It shows the lots with every result reviewed or accepted from the supplier's certificate that you may release or reject, certificates to issue and withdrawn certificates with no recipient notification recorded; the sampling deviations, sample receipts and storage excursions awaiting quality; one count of everything awaiting your approval with each kind that has some; open investigations, impact assessments and out-of-trend evaluations; signals nobody has picked up; and the dates that block work. A lot or a draft you authored, recorded or edited is never counted as yours to decide or sign, whatever other roles you hold; a lot whose release needs a qualification you lack still counts, since you may reject it. Each list behind an approval has an **Awaiting my approval** choice (**Awaiting my approval, staff and equipment** for qualifications, **Awaiting my acceptance** for intended use and rehearsals), the out-of-specification investigations have a **Phase** filter, the material lots have the queue **All results reviewed, awaiting my decision**, the supplier list has a **Status** filter, and **Reagents and standards** has **Past last day of use, stock left**. QC flow's **All results reviewed** now also holds lots answered wholly or partly by supplier results accepted in place of tests, as long as each acceptance still stands.

## Technical notes

- New page `quality:quality_dashboard` (`/dashboard/quality/`), served only to the quality role; the home page opens it first for a person holding it, unless their last chosen tab is still offered.
- New list values: `status=mine` on the specification, method, sampling plan, rule set, method evidence, monitoring point, trend chart, stability protocol, qualification, contract laboratory, supplier, intended use and rehearsal lists; `phase=laboratory|full` on the investigation list; `queue=results-reviewed-mine` on the material lot list; `status=expired_stock` on the reagent list; a Status filter on the supplier list.
- The rule set list moves onto the shared list grid (column choice kept per user under `core.rules`) with a Status filter.
- The lot queue `results-reviewed` reads the release gate's own conditions on tests and supplier results (`analytical.gates.nothing_left_to_answer`), counting only acceptances the gate counts (signed, still standing, for the current requirement). It reads a supplier results source named by `ANALYTICAL_SUPPLIER_RESULTS` through its existing `lot` and `standing_by_lot` methods, so a source needs no new method; the gate's reading runs once for each lot ready but for its supplier results.
- The attention thresholds for quality assessment, investigation and impact assessment set on **Targets and thresholds** now apply on this dashboard.
- The demonstration laboratory leaves a new draft rule set (`chemical-proposal`) and a new version of the solvent's specification, both drafted by `demo_config_author`, for approval.
- QC flow's **Sample receipts to assess** now leaves out disposed samples, as the sample list's filter already did, and its withdrawn certificates queue reads **Withdrawn, no recipient notification recorded**.
