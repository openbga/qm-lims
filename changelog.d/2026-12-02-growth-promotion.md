---
date: 2026-12-02
type: added
impact: high
title: Release a culture medium only on a passing growth-promotion check
area: Laboratory
link: laboratory:reagent_list
pr: 97
---
A reagent lot or a prepared solution can now be recorded as a **Culture medium**. While it awaits release, an analyst or quality person records its growth-promotion check with **Record growth-promotion check**: one result for each test organism, judged by the criteria of the harmonised pharmacopoeial tests (colonies within a factor of 2 of the inoculum, clearly visible growth, no growth where the medium inhibits, or reactions comparable to an approved lot). The medium is released only when a check in force passed and none failed, by a reviewer who recorded none of its checks and set none aside; a quality person sets aside a check whose test was not valid with a signature, and the reagents list filters **Culture medium awaiting a passing growth-promotion check**.

## Technical notes

- Migration `laboratory.0012` adds `ReagentLot.culture_medium` (false on every existing lot, with a database default so the previous release keeps recording lots while a deployment migrates) and `GrowthPromotionCheck`, with database guards: a check is inserted in force for a culture medium awaiting release and passes exactly when every result does, what it records never changes, it is set aside once while its lot awaits release, and a culture medium becomes released only with a passing check in force and no failing one. See `docs/operations.md`.
- New pages `laboratory:reagent_growth_check` and `laboratory:growth_check_set_aside`. New audit actions `reagent.growth_check_recorded` and `reagent.growth_check_set_aside`; setting a check aside is signed with the meaning `set_aside`.
- The evidence recorded with a use of a culture medium adds `growth_promotion` (the id of the check it was released on).
