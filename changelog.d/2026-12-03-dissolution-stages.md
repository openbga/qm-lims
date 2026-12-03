---
date: 2026-12-03
type: added
impact: high
title: Judge a dissolution test in stages by the harmonised acceptance tables
area: Testing
link: catalog:specifications
pr: 107
---
A numeric test in % or % of label claim can now carry an **Acceptance table in stages** when it is added to a draft specification: the harmonised table of a quantity Q (immediate release, or the buffer stage of delayed release), of a range stated at one time point (extended release) or of the acid stage (delayed release), built from the test's limits. Analysts record the units one by one; when a stage is not met, the test record names the next stage's units to test, and the result is out of specification only when the last stage is not met. The time points of the same dosage units go on to a stage together. The test record shows each stage's criteria and outcome, and the certificate prints the table and the stage the result was decided at.

## Technical notes
- Catalog migration 0014 adds `SpecificationTest.stages` (an `oq.stage-table/1` table, null for every other line). A line with a table is frozen as `oq.test-requirement/6`: the `/2` keys plus `stages`, with any method that counts no plates. Lines without a table keep their content, hash and payload unchanged.
- The lot's release evidence, and the result evidence of a stability pull or a reassessment, carry `stage` (`reached`, `of`, `units`) for a result judged in stages only. The printed `acceptance` text of such a result is the whole table.
- A release before this one cannot parse an `oq.test-requirement/6` requirement (the test is held there): add tables in stages once every server of the deployment runs this release, and do not roll back after a lot froze one.
- A supplier's result is refused in place of a test judged in stages, and a contract laboratory's report of one cannot be recorded.
