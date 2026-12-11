---
date: 2026-12-11
type: added
impact: high
title: A quality dashboard of the decisions, approvals and investigations waiting for quality
area: Dashboard
link: quality:quality_dashboard
pr: 146
---
Quality staff now open the **Quality** tab of the home page, before the reviewer's and the analyst's. It shows the lots with every result reviewed that you may decide, certificates to issue and withdrawn certificates whose recipients are not notified; the sampling deviations, sample receipts and storage excursions awaiting quality; one count of everything awaiting your approval with each kind that has some; open investigations, impact assessments and out-of-trend evaluations; signals nobody has picked up; and the dates that block work. A lot or a draft you authored, recorded or edited is never counted as yours to sign, whatever other roles you hold. Each list behind an approval has an **Awaiting my approval** choice (**Awaiting my acceptance** for intended use and rehearsals), the out-of-specification investigations have a **Phase** filter, the material lots have the queue **All results reviewed, awaiting my decision**, and **Reagents and standards** has **Past last day of use, stock left**.

## Technical notes

- New page `quality:quality_dashboard` (`/dashboard/quality/`), served only to the quality role; the home page opens it first for a person holding it.
- New list values: `status=mine` on the specification, method, sampling plan, rule set, method evidence, monitoring point, trend chart, stability protocol, qualification, contract laboratory, supplier, intended use and rehearsal lists; `phase=laboratory|full` on the investigation list; `queue=results-reviewed-mine` on the material lot list; `status=expired_stock` on the reagent list; a Status filter on the supplier list.
- The attention thresholds for quality assessment, investigation and impact assessment set on **Targets and thresholds** now apply on this dashboard.
- The demonstration laboratory leaves a new version of the chemical rule set and of the solvent's specification, drafted by `demo_config_author`, for approval.
- QC flow's **Sample receipts to assess** now leaves out disposed samples, as the sample list's filter already did.
