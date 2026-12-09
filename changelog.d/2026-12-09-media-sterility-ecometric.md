---
date: 2026-12-09
type: added
impact: medium
title: Record the sterility of culture media and the ecometric growth index
area: Laboratory
link: laboratory:reagent_list
pr: 131
---
A check of a culture medium can now record the **sterility of the uninoculated medium**: the plates or tubes incubated without inoculation, how many showed growth and the most your procedure allows. It can also record the **ecometric growth index** of a solid medium, from 0 to 5, against the minimum your procedure states for a target organism or the maximum for a non-target organism. A check of sterility alone does not release a medium: the lot is released only on a passing check with a result of a test organism, and sterility read once the medium is in use is recorded as a check in use, which stops the lot's use when it fails.

## Technical notes
- Laboratory migration 0018 replaces the guard of a culture medium's release (`laboratory_guard_medium_release`): the passing check in force it requires must hold a result other than `sterility`. Reversing it fails once a check records sterility or an ecometric index, and the previous release cannot show such a check: roll back the application only before one is recorded.
- New result properties stored in a check's results: `sterility` (with `units`, `units_grown` and `maximum`; `organism` and `strain` empty and `inoculum` null), `ecometric_growth` (`index`, `minimum`) and `ecometric_inhibition` (`index`, `maximum`). Audit actions are unchanged. A reagent's use evidence names, as `growth_promotion`, the latest passing check with a result of a test organism.
