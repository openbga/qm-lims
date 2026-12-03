---
date: 2026-12-03
type: added
impact: high
title: Judge uniformity of dosage units by the acceptance value of content uniformity
area: Testing
link: catalog:specifications
pr: 108
---
A numeric test in % of label claim can now carry the content-uniformity table in **Acceptance table in stages**, with L1 (15.0 unless stated otherwise) as its upper limit and, when the specification states others, the **Target content T** and **L2**. Analysts record the content of 10 units; when their acceptance value exceeds L1 the test record asks for 20 more, and 30 units conform when their acceptance value is within L1 and no unit lies outside the L2 bounds around M. The result is the acceptance value, the test record shows its terms (mean, standard deviation, M) for each stage, and the certificate prints "Acceptance value of N units".

## Technical notes
- The table is stored in the existing `SpecificationTest.stages` as `oq.stage-table/2`: `reference` (target T and the 98.5 – 101.5 window of M) and the criteria `acceptance_value` (k, L1) and `deviation` (L2). Dissolution tables stay `oq.stage-table/1`; no migration.
- The lot's release evidence and the certificate data add `quantity: acceptance_value` to a result's `stage` when its reportable value is the acceptance value. The printed decision rule mentions content-uniformity results.
- The acceptance value is rounded half up to the line's decimals (at least one) from exact arithmetic; the line must state at least one decimal place. Units recorded after a met stage are judged by the next stage, as for dissolution, and lines tested on the same units (several drug substances) are judged on their own.
- A release before this one cannot parse an `oq.stage-table/2` table (the test is held there): add content-uniformity lines once every server of the deployment runs this release, and do not roll back after a lot froze one.
