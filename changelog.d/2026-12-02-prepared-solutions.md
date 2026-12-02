---
date: 2026-12-02
type: added
impact: high
title: Prepare a solution from several lots, and standardize a volumetric solution
area: Laboratory
link: laboratory:reagent_list
pr: 95
---
A solution prepared in the laboratory is recorded with **New prepared solution** on the reagents list, listing each lot used with the quantity taken (**Add a lot** for more). Every lot must be fit for use on the day of preparation, and the solution's last day of use is the earliest of the lots' last days of use and the end of its own **Period from preparation**; an earlier day can be set, never a later one. A volumetric solution is not used until its factor is recorded with **Record standardization**, and each use keeps the factor in force.

## Technical notes

- Migration `laboratory.0009` adds the lots used of a prepared solution (`PreparationComponent`), its period from preparation, the volumetric mark and standardizations; each solution recorded earlier gets its one source lot as its lot used, without a quantity. The old source-lot column stays in the table for the previous release while a deployment migrates; see the upgrade note in `docs/operations.md`.
- **New reagent lot** now records reagents and reference standards only. New pages `laboratory:reagent_prepare` and `laboratory:reagent_standardize`; new lookup `preparation-sources`. New audit actions `reagent.prepared` (with the lots used, the quantities and the calculated last day) and `reagent.standardized`.
- A volumetric solution with no standardization is refused at entry and checked again at review and approval for the moment it was used. The evidence recorded with each use of a volumetric solution adds `factor` and `standardized_on`.
- A solution is released only while every lot it was prepared from is released, and not by whoever recorded one of its standardizations; a lot rejected later holds the results recorded with any solution that lists it. A solution prepared from a volumetric lot keeps the factor in force with that lot.
