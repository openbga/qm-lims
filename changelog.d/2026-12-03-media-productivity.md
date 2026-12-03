---
date: 2026-12-03
type: added
impact: high
title: Check culture media by productivity ratio and selectivity factor against a reference medium
area: Laboratory
link: laboratory:reagent_list
pr: 106
---
A growth-promotion check of a culture medium can now record the performance tests of food and water microbiology. Name the **Reference medium** inoculated alongside, then choose **Productivity ratio against the reference medium** (the colonies on the medium's plates over those on as many plates of the reference medium, for example 0.86 for 175 and 204 colonies) or **Selectivity factor against the reference medium** (the difference of the highest dilutions with growth, at least a value when nothing grew on the medium), with the **Minimum your procedure states**; the result passes at or above it. Growth and inhibition can also be scored 0 to 2 (2 passes for growth, 0 or 1 for inhibition), and specificity records whether a non-target organism's colonies are typical of the target. The software suggests no minimum: each comes from the laboratory's procedure, and a new check starts with the minimums of the latest one of the same medium.

## Technical notes
- Laboratory migration 0013 adds `GrowthPromotionCheck.reference_medium` (another culture medium, never the lot checked) and an insert trigger that requires it for a result whose property is `productivity` or `selectivity`. The existing guard keeps it unchanged once recorded.
- New result properties in a check's `results`: `productivity` (`colonies`, `reference_colonies`, `ratio`, `minimum`), `selectivity` (`reference_dilution`, `medium_dilution`, `lowest_dilution`, `factor`, `at_least`, `minimum`), `scored_growth` and `scored_inhibition` (observations `score_0` to `score_2`) and `specificity` (`typical`, `not_typical`). Checks recorded before keep their results unchanged.
- The audit event `reagent.growth_check_recorded` carries the reference medium with the check. A release before this one records no ratio or factor and cannot show a check that holds one (its lot page fails): record them once every server of the deployment runs this release, and do not roll back to an earlier release after one is recorded.
- A field a property does not use is now refused with the property's name ("… takes no colonies on the medium: clear it.") instead of the earlier wording, and colonies are typed with the digits 0 to 9 only.
