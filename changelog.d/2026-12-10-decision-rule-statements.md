---
date: 2026-12-10
type: added
impact: high
title: State results as a pass, conditional pass, conditional fail or fail, and set the guard band as a multiple of U
area: Specifications
link: catalog:specifications
pr: 132
---
A numeric test of a specification can now use a **Non-binary statement** as its decision rule: results conform within the limits as stated and are also stated as a pass, a conditional pass (closer than the guard band to a limit), a conditional fail or a fail. A conditional pass shows on the test, in its status ("Reviewed · conditional pass"), in the release evidence and on the certificate; a conditional fail opens an investigation. Guarded acceptance and the non-binary statement also take a **Guard band multiplier r**, so the guard band can be 1.5 U or 0.83 U instead of U.

## Technical notes
- Migration `catalog.0018_specification_test_guard_band` adds `SpecificationTest.guard_band_multiplier`, widens `decision_rule` to take `non_binary` and adds the constraint `specification_test_guard_band`. Reversing it is refused once a line states a non-binary statement or a guard band multiplier.
- The frozen `decision_rule` of an `oq.test-requirement/7` line gains `multiplier` and `guard_band` (w = r U, rounded up to the line's precision) for a non-binary statement or a guard band other than U. Lines with guarded acceptance and w = U keep the four keys they had. Releases before this one hold a test frozen with the new keys, so add such lines only once every server of the deployment runs this release.
- The release evidence and the certificate data (`oq.certificate-data/1`, added keys only) carry `multiplier`, `guard_band` and, for a non-binary statement, the result's `statement`. The `test.submitted` audit event records `statement` for such a line.
