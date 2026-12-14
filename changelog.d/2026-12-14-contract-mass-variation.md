---
date: 2026-12-14
type: added
impact: medium
title: Record a contract laboratory's mass variation results
area: Testing
link: analytical:test_list
---
On the test record, choose **Record contract laboratory result** to enter the assay result A and each mass on the report. A must match the reviewed assay for the same material exactly. If another assay replaces it before submission, check the report and enter A again in a correction.

## Technical notes
- Each reported mass keeps the entered A and the reviewed test, code, value and unit under `Observation.eligibility.contract.assay`. The audit shows this evidence before and after a correction.
- A correction that changes the reviewed assay requires a new approval check, even if the value stays the same.
- No migration or change to certificate wording.
