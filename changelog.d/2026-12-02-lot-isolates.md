---
date: 2026-12-02
type: added
impact: high
title: Identify the isolates picked from a lot's microbiological tests before its release
area: Testing
link: analytical:isolate_list
pr: 100
---
On a lot's count in CFU that shows colonies, or on a test for the presence or absence of a microorganism such as Salmonella, an analyst now records each colony picked for identification with **Record isolate** on the test, then what it was identified as with **Record identification**, under the same rules as isolates of monitoring samples. A reviewer who recorded neither the isolate nor the identification signs **Review identification**, and the lot's QC disposition waits until every isolate of its tests has a reviewed identification; the disposition page names the isolates with their organisms, and whoever recorded them does not sign the release. The new **Isolates** tab under **Testing** filters by state, level, cell form and lot state and finds an organism.

## Technical notes

- Migrations `analytical.0016` (tables `Isolate` and `IsolateIdentification`) and `analytical.0017` (database guards): isolates are taken only from a lot that is not released, from a count in CFU with a current replicate above 0 or from a test whose expected result is absent or present, and never change except their revision; identifications are never deleted and change only by their review, never once replaced or once the lot is released; a count an isolate was picked from is not corrected to no growth (checked at commit); a lot is not released while an isolate of its tests has no reviewed identification (a trigger on `quality_lot`). See `docs/operations.md`.
- New pages `analytical:isolate_list`, `analytical:isolate_new`, `analytical:isolate_detail`, `analytical:identification_record` and `analytical:identification_review`. New audit actions `lot_isolate.recorded` and `lot_isolate.identification_recorded`; the review is signed with the meaning `reviewed` and frozen as `oq.lot-isolate-identification/1`.
- The lot's analytical evidence (`analytical.lot-evidence/1`, frozen at release) adds `isolates` when the lot has any: each isolate with its test, its current identification, that identification's hash and whether it was reviewed. Evidence of lots without isolates keeps its shape. Isolate and identification recorders join the lot's `author_ids`.
- The identification levels, checks and forms of monitoring isolates move to the shared `laboratory.organisms`, `laboratory.organism_forms` and `laboratory.organism_ui`; monitoring's tables and behaviour are unchanged.
