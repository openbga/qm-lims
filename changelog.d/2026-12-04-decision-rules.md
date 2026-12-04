---
date: 2026-12-04
type: added
impact: high
title: Judge numeric results by a decision rule with the laboratory's measurement uncertainty
area: Specifications
link: catalog:specifications
pr: 116
---
When adding a numeric test to a draft specification version, quality can state the laboratory's expanded measurement uncertainty **U** at the limits, its coverage factor **k** and where it was evaluated, with a **Decision rule**. **Simple acceptance** judges results against the limits as stated and shows U beside them. **Guarded acceptance** moves each limit inside by U: a result conforms only when it lies at least U inside every limit, and a result in that guard band is investigated like any result that does not conform. The rule shows with the acceptance criterion on the test, the review and the certificate, which also says how conformity is judged.

## Technical notes
- Migration `catalog.0016_specification_test_decision_rule` adds `decision_rule`, `uncertainty`, `coverage_factor` and `uncertainty_basis` to specification tests, with a database check that a rule is complete and only on a numeric line not judged in stages.
- A line that states U is frozen as `oq.test-requirement/7` (the `/2` keys and `decision_rule`: `rule`, `uncertainty`, `coverage_factor`, `basis`); its approved content and the audit event `specification_revision.test_added` carry `decision_rule`. Lines without U keep their content, hash and payload.
- The lot's release evidence and the certificate data add `decision_rule` (with `acceptance_lower` and `acceptance_upper`) to such a result's limits. The printed "How conformity is judged" text now describes guarded acceptance, and a certificate prints it whenever a result carries a rule.
- Two specifications of a lot that state a test with another rule or U differ ("measurement uncertainty and decision rule") and are decided by quality.
