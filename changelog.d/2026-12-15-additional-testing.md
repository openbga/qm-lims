---
date: 2026-12-15
pr: 221
type: added
impact: high
title: Test a released lot for a complaint, return or other event
area: Lots
link: quality:lot_list
---
On the released lot, quality can select **Open additional testing** and choose tests from the specification at release. An independent quality person signs whether the results agree and links an impact assessment or explains why none is needed if they differ. The lot, its export and the product review data show the comparison while the release results and issued certificates stay unchanged.

## Technical notes

- Apply `quality.0017_additional_testing`. Event testing uses the existing reassessment test owner with a separate conclusion that cannot set a retest date.
- Opening records `lot.additional_testing_started`. The comparison signature records `signed.results_compared` with `oq.additional-testing/1` evidence.
- Lot exports add `additional_testing` and `additional_tests`. Product review exports add `additional-testing.csv`.
