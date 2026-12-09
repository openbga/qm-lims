---
date: 2026-12-09
type: added
impact: high
title: Check liquid media, diluents and culture media in use
area: Laboratory
link: laboratory:reagent_list
pr: 130
---
A growth-promotion check can now record a liquid medium **subcultured** for growth or inhibition against the colonies your procedure states, **turbidity** scored 0 to 2, and the **survival** of an organism in a diluent or transport medium, which passes when the colonies after holding are within ±30 % of those at the start. Once a medium is released, an analyst or quality person records a check of it in use with **Record check of medium in use** on the lot's page. A check in use that fails stops the lot's use and shows it as **Failed in use** on its page, its label and the laboratory overview, until a quality person who did not record the check sets it aside with a signature or the lot is rejected.

## Technical notes
- Laboratory migration 0017 adds `GrowthPromotionCheck.purpose` (`release` or `in_use`, database default `release`, so the previous release keeps recording checks for release while the deployment migrates) and replaces the check guard: a check in use is inserted only for a released culture medium not used up, and set aside only while its lot is released. Reversing it fails once a check in use exists. Trending migration 0006 refuses an alert of media performance that names a check in use; trend charts plot checks for release only.
- New result properties stored in a check's results: `liquid_growth`, `liquid_inhibition`, `turbidity` and `survival`, with the fields `fewer_than`, `mixed_with` and `initial_colonies`. Audit actions are unchanged: `reagent.growth_check_recorded` and `reagent.growth_check_set_aside` now record the check's purpose. A reagent's use evidence names the latest passing check in use as `in_use_check`.
