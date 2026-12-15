---
date: 2026-12-15
pr: 222
type: added
impact: high
title: Judge microbiological results across separate sample units
area: Testing
link: catalog:specifications
---
Quality can set the sample size, number allowed, limits and number of outcomes on a specification test. Analysts record each unit separately. After independent review, **Satisfactory** and **Acceptable** pass. **Unsatisfactory** opens an investigation and blocks QC release. The lot page, printed record and certificate show the plan, each unit and the outcome.

## Technical notes

- Apply `catalog.0021_sample_units` and `analytical.0023_sample_units`. The signed specification includes the plan. Earlier requirements keep their existing shape.
- The new `oq.test-requirement/9` contract numbers the sample units in the existing observation slots. Certificate data adds `unit_plan` only to affected results. Results appear in unit order.
- The prior database constraint allows at most ten plate sets. Reversing the migration will fail if a test already holds more.
