---
date: 2026-12-07
type: added
impact: high
title: Record the quantity of sample each test used and what it was taken from
area: Testing
link: analytical:test_list
pr: 123
---
**Record sample used** on an open test of a lot records the quantity of sample the test used and whether it was taken from the sample itself or one of its aliquots. A quantity is refused beyond what is left, and one recorded in error is withdrawn with a reason. The test's page and review page show what the test used; the sample and aliquot pages show what is left after aliquots and tests and which tests used them.

## Technical notes
- Migration `analytical.0021_sample_uses` adds `SampleUse` and `SampleUseWithdrawal`, both append-only. Database triggers allow a use only on an open test of a lot in quarantine, naming that test's sample, and an aliquot of that sample that was neither disposed of nor withdrawn; a withdrawal only while the test is open.
- New setting `ANALYTICAL_SAMPLE_MATERIAL` (default `config.integrations.SampleMaterial`): without it no quantity is recorded. `SAMPLING_TESTING` gains `uses(sample)`.
- Audit actions `sample_use.recorded` and `sample_use.withdrawn`, on the test. Recording or withdrawing advances the test's and the lot's revisions; whoever does it is an author of the test's data and does not review it.
- An aliquot a standing use names is no longer withdrawn as recorded in error. A test with a recorded use counts as tested in the laboratory, so a supplier's result no longer stands in for its requirement.
- The lot record export adds the sections `sample_uses` and `sample_use_withdrawals`.
