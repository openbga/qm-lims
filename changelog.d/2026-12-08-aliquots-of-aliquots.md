---
date: 2026-12-08
type: added
impact: medium
title: Take an aliquot from an aliquot
area: Sampling
link: sampling:sample_list
pr: 125
---
**Take aliquot** on a stored aliquot's page records a portion of it in a container of its own, identified by the aliquot's identifier and its number, for example SYN-S-1-A1-A1. It never takes more than is left of the aliquot, and tests of the sample can use it like any aliquot. The aliquot's page shows **Taken from**, **Left after aliquots and tests** and the aliquots taken from it; the sample's page lists every aliquot in the order of its lineage.

## Technical notes
- Migration `sampling.0008_aliquots_of_aliquots` adds `SampleAliquot.parent` (the aliquot it was taken from, of the same sample), widens `identifier` to 120 characters and numbers aliquots per sample (`sample_aliquot_number`, now for aliquots taken from the sample) or per parent (`sample_aliquot_parent_number`). It replaces the insert guard of 0007: an aliquot taken from an aliquot names one that has not ended and is identified as its identifier and `-A` with its number. The custody guard now refuses to withdraw an aliquot while an aliquot taken from it is not withdrawn.
- The `aliquot.taken` audit event of an aliquot taken from an aliquot adds `taken_from`, and `left` is what is left of that aliquot.
- The lot record export's `sample_aliquots` section carries the new `parent` field, and the Scan page accepts identifiers of up to 120 characters.
