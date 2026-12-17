---
date: 2026-12-16
type: added
impact: high
title: Verify cleaning of production equipment with swab and rinse samples
area: Cleaning
link: cleaning:plan_list
---
Quality can write a cleaning verification plan for a piece of production equipment: the sampling locations, swab or rinse, and for each residue the method version and the limit as the site approved it. A second quality person signs each version. After a cleaning, analysts log one labelled sample per location under **Cleaning** and test it on the Testing pages like any other test, with independent review and an investigation of a result above its limit. A quality person who did none of the work signs whether the verification met the plan. Cleaning again starts a new verification linked to the failed one, which stays on the record. The conclusion does not release the equipment.

## Technical notes

- New app `cleaning` with migrations `cleaning.0001_initial` and `cleaning.0002_cleaning_guards` (PostgreSQL triggers: plans and samples never change, approved versions and their lines never change, a concluded verification never changes, nothing is deleted except a draft's lines).
- Migration `analytical.0024_cleaning_tests` adds `AnalyticalTest.cleaning_sample`, a fourth subject of a test beside a lot, a stability pull and a reassessment, and extends the linked-test trigger. Migration `planning.0004_cleaning_work` adds the turnaround target kind `cleaning`.
- New setting `ANALYTICAL_CLEANING_SAMPLES = "config.integrations.CleaningSamples"`; without it no cleaning sample is tested.
- Frozen content schemas `oq.cleaning-plan/1` and `oq.cleaning-verification/1`. Signature meanings `approved` (plan version) and `concluded` (verification). Audit actions `cleaning_plan.created`, `cleaning_version.*`, `cleaning_verification.started`, `cleaning_verification.visual_recorded` and `cleaning_sample.logged`.
- The laboratory archive now writes `oq.laboratory-archive/5`, or `/6` with `--equipment-uses`, adding the cleaning tables. The checker still reads versions 1 to 4 and treats a newer archive of the same selection as an upgrade.
- A cleaning sample's test takes no isolate, no quantity used and no quality event link. A new label kind `cleaning_sample` prints the sample's reference.
