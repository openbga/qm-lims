---
date: 2026-12-02
type: fixed
impact: medium
title: A lot's exported record holds the plates of its counts
area: Lots
link: quality:lot_list
pr: 100
---
The package from **Export record** on the lot page now includes the plates of every count read on plates (incubator, temperatures, dilutions and each plate's colonies as first read, or why they gave no count), in a section **Plates**. Earlier packages held the counts calculated from them but not the plates.

## Technical notes

- `oq.lot-record/1` gains the section `plate_sets` (`analytical.PlateSet`); the schema name is unchanged because sections are listed, not fixed.
