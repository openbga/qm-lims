---
date: 2026-12-03
type: added
impact: high
title: Identify the isolates of stability pulls and reassessments
area: Testing
link: analytical:isolate_list
pr: 102
---
Colonies picked from a count in CFU or a presence or absence test of a stability pull or of a reassessment are now recorded with **Record isolate** on the test's page and identified and reviewed like the isolates of a lot's tests. The pull's and the reassessment's pages list them. A pull is accepted, recorded as missed or its study closed, and a reassessment concluded or withdrawn, only once every isolate of their tests has a reviewed identification; whoever recorded an isolate or an identification of one does not accept the pull or conclude the reassessment, and the signature freezes the isolates with their identifications. **Testing › Isolates** has a **Tested for** filter, and **Trends › Flora** counts these isolates with lots' tests on the day the pull was pulled or the reassessment's sample taken.

## Technical notes

- Migration `analytical.0018` replaces the database check of the isolate and identification guards so that tests of a pulled pull in an active study and of an open reassessment take isolates, and adds triggers on `stability_pull`, `stability_study` and `quality_reassessment` that refuse leaving `pulled`, `active` or `open` while an isolate of their tests has no reviewed current identification. It adds no table and rewrites none.
- A pull's acceptance evidence (`stability.pull-results/1`) and a reassessment's conclusion evidence (`oq.reassessment-results/1`) gain an `isolates` list only when isolates were picked; the audit events keep the `lot_isolate.*` actions, with the test's stability pull or reassessment in place of its lot and sample.
