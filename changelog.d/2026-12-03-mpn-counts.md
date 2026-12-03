---
date: 2026-12-03
type: added
impact: high
title: Count in tubes by the most probable number
area: Specifications
link: catalog:methods
pr: 104
---
A method's plate count can now be a most probable number (MPN). Choose **Most probable number** under **How the count is calculated** when you set the plate count of a draft method version, with the broth and the fewest tubes at each dilution; its test lines are numeric in MPN/g or the new unit MPN/mL. Analysts then record tubes instead of plates: **Tubes into the incubator** with each dilution's factor, volume and tubes, and, within the incubation window, the **Positive tubes** of each dilution. The MPN is calculated as in Appendix 2 of the FDA Bacteriological Analytical Manual and its tables, for example 43 MPN/g for 3, 1 and 0 positive tubes of 0.1, 0.01 and 0.001 g, and the test page shows approximate 95 % confidence limits and how rare the outcome is. No positive tube gives a result below the MPN of one positive tube; tubes that are all positive give no result and are kept as not countable.

## Technical notes
- A plate count with `schema: oq.plate-count/2` and `rule: mpn` (no count fields); tube dilution rows hold `tubes` and, once read, `positive`, and a plate set of tubes keeps the positive tubes of each dilution in `counts`. The calculation record holds `rule`, the `tubes` read, `mpn` (six figures), `limits`, `rarity`, `category` and `less_than`.
- New result unit `MPN/mL` (catalog migration 0013 changes field choices only).
- A release before this one refuses rule `mpn`: approve a most-probable-number plate count only once every server of the deployment runs this release.
