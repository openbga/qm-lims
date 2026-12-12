---
date: 2026-12-03
type: added
impact: high
title: Judge an inspection count by a single or double sampling plan
area: Testing
link: catalog:specifications
pr: 110
---
A count test in the unit count can now carry a sampling plan by attributes in **Acceptance table in stages**: single sampling, or double sampling with a second sample when the first does not decide. Quality enters the sample sizes and the accept and reject numbers from the laboratory's approved plan, and whether it counts nonconforming units or nonconformities. Analysts record the count found in each sample; the test record shows which sample accepts or rejects, a rejection opens an investigation, and the certificate prints the units inspected.

## Technical notes
- The plan is stored in the existing `SpecificationTest.stages` as `oq.stage-table/4` (`counts`, and for each sample its `sample` size and a criterion `nonconforming` with `accept` and `reject`). No migration.
- `oq.test-requirement/6` accepts a count line in the unit `count` with such a plan: no rounding, one replicate (one count per sample) judged by the plan only, and the upper limit the accept number of the last sample.
- The lot's release evidence and the certificate data add `quantity: nonconforming`, `counts` and `inspected` to a result's `stage`. The printed decision rule mentions counts judged by a sampling plan.
- Releases before this one cannot parse an `oq.stage-table/4` table, so a test frozen with one is held there. Add sampling plans only once every server of the deployment runs this release. Do not roll back after a lot has frozen one.
