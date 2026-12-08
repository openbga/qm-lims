---
date: 2026-12-08
type: added
impact: medium
title: Record the quantity used by the tests of stability pulls and reassessments
area: Stability
link: stability:pull_list
pr: 124
---
**Record sample used** now works on the open tests of a stability pull and of a reassessment: the quantity comes from the material pulled or the sample taken for the reassessment, and is refused beyond what is left of it across its tests. A pull recorded in a unit the laboratory does not count in, such as tablets, takes any unit and nothing is deducted. The pull and the reassessment show **Left after tests** and a **Used by tests** list.

## Technical notes
- Migration `analytical.0022_pull_sample_uses` makes `SampleUse.sample` optional (empty for a test of a pull or a reassessment), adds a check that an aliquot is named only with its sample, and replaces the insert and withdrawal guards of 0021: a use of a pull's test is accepted while the pull is pulled in an active study, a use of a reassessment's test while it is open, and neither names a sample or an aliquot.
- The adapters named by `ANALYTICAL_STABILITY_PULLS` and `ANALYTICAL_REASSESSMENTS` gain `material(subject)`, returning `analytical.contracts.Material`; an adapter without it records no quantity for those tests.
- Recording or withdrawing a use on such a test advances the pull's or the reassessment's revision; whoever does it is an author of the test's data, so does not accept the pull or conclude the reassessment. Audit actions are `sample_use.recorded` and `sample_use.withdrawn`, as for a lot's test.
- The lot record export already lists these uses in `sample_uses`.
