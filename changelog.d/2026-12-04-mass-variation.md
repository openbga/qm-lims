---
date: 2026-12-04
type: added
impact: high
title: Judge uniformity of dosage units by mass variation, from each unit's mass and the assay result
area: Testing
link: catalog:specifications
pr: 113
---
A numeric test in % of label claim can now carry the mass-variation table in **Acceptance table in stages**, with **Masses weighed in** (mg or g) and the **Assay line** of the same specification whose result is A. Analysts record each unit's mass (**Mass of the unit**); once the reviewed assay result of the same sample counts, the test record shows each unit's estimated content, w × A / W̄, and the acceptance value is judged as for content uniformity: 10 units, then 20 more when it exceeds L1. A is frozen with the result when it is submitted, and a result whose assay result no longer counts is not reviewed or counted toward the lot's disposition.

## Technical notes
- The table is stored in `SpecificationTest.stages` as `oq.stage-table/5`: `oq.stage-table/2` with `mass` (`unit`, `assay`). Approval refuses a mass-variation line whose assay line is missing from the version, not numeric in the same unit, judged in stages, or not required when the mass-variation line is required.
- Migration `analytical.0019_mass_variation` adds `AnalyticalTest.assay_result` (the test, label, code, value and unit of A, frozen at submission and cleared on return), a check constraint that it is set only on an evaluated test, and adds the column to those the test guard trigger lets an open or submitted test change. Migration `catalog.0015_calculation_mass_units` offers mg and g as the unit of a method calculation, so a capsule's net mass (gross less shell) can be calculated.
- The audit events `test.submitted` and `test.returned` carry `assay_result` for mass variation. The release evidence's `stage` and the certificate data add `assay` (`test_code`, `value`, `unit`) and `mass_unit`; the certificate adds the line "By mass variation: masses in mg, assay result A …" under the result. The printed decision rule mentions mass-variation results.
- While no assay result counts, only the 10 units of stage 1 are recorded. A supplier's result cannot be proposed for the assay line of a mass variation. When the assay of a stability pull or reassessment failed, its unjudged mass variation is reported as `not_judged` in the pull's and the reassessment's result evidence and blocks neither.
- Requirements that state a mass-variation line without its assay line hold that line; a stability protocol that tests it without the assay at the same time point is not approved. Replacing a lot's requirements supersedes a submitted or reviewed mass-variation result whose assay test it supersedes.
- A release before this one cannot parse an `oq.stage-table/5` table (the test is held there): add mass-variation lines once every server of the deployment runs this release, and do not roll back after a lot froze one or after migration 0019.
