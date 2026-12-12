---
date: 2026-12-03
type: added
impact: high
title: Count food samples by the weighted mean of the plates in a counting range
area: Specifications
link: catalog:methods
pr: 103
---
A method's plate count can now be calculated by the weighted mean of food methods instead of the harmonised pharmacopoeial rule. Choose it under **How the count is calculated** when you set the plate count of a draft method version, and give the counting range in **Fewest colonies counted** and **Most colonies counted**, for example 15 to 300. The count adds the colonies of every plate in the range and divides them by the product those plates received, rounded to two significant figures as in the FDA Bacteriological Analytical Manual. When no plate is in the range, the plates below it give a count marked **est.**, for example est. 100 CFU/g, on the test, its reportable result and the certificate.

## Technical notes
- New plate-count schema `oq.plate-count/2` (`rule: weighted`, `count_low`, `count_high`); the harmonised rule is still frozen as `oq.plate-count/1`, unchanged, so existing methods and tests keep their content and hashes. No migration.
- The calculation record of a replicate counted by the weighted mean holds `rule`, the `plates` used, `colonies`, `product` (a fraction of g or mL) and `estimated`. An estimated replicate's value text and the test's reportable text start with `est. `.
- A release before this one refuses `oq.plate-count/2`: approve a weighted plate count only once every server of the deployment runs this release.
