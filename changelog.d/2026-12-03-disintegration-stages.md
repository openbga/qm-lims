---
date: 2026-12-03
type: added
impact: high
title: Judge disintegration in stages, 6 units then 12 more
area: Testing
link: catalog:specifications
pr: 109
---
A qualitative test expected to conform can now carry the disintegration table in **Acceptance table in stages**; its criterion states the time and the medium, such as "Disintegrates within 15 minutes in water at 37 °C". Analysts record each unit as Conforms or Does not conform with what they saw. When 1 or 2 of the first 6 units do not conform, the test record asks for 12 more, and the test conforms when at least 16 of the 18 do. When 3 or more of the first 6 do not conform, the test is out of specification without 12 more units. The certificate prints "N of M units conform".

## Technical notes
- The table is stored in the existing `SpecificationTest.stages` as `oq.stage-table/3`, whose criterion `outcome` allows at most `outside` units that do not conform. No migration.
- A line judged in stages may now be qualitative: `oq.test-requirement/6` accepts a qualitative line expected to conform with this table, its replicates the 6 units of stage 1 judged by the table only (`replicate_limits` false).
- The lot's release evidence and the certificate data add `quantity: outcome` and `conforming` (the number of units that conform) to a result's `stage`. The printed decision rule mentions disintegration results.
- Releases before this one cannot parse an `oq.stage-table/3` table, so a test frozen with one is held there. Add disintegration lines only once every server of the deployment runs this release. Do not roll back after a lot has frozen one.
