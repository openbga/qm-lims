---
date: 2026-12-07
type: added
impact: high
title: Divide a received sample into aliquots and follow each one
area: Sampling
link: sampling:sample_list
pr: 122
---
**Take aliquot** on a received sample's page records a portion of it in a container of its own: the quantity taken, what it is for, the container and where it is stored. Each aliquot gets its own identifier and label, and is moved, recorded used up, disposed of once nothing keeps it, or withdrawn when recorded in error. The sample's page lists its aliquots and what is left. Storage excursions and the lot record export include aliquots.

## Technical notes
- Migration `sampling.0007_sample_aliquots` adds `SampleAliquot` and `AliquotCustody`. Database triggers keep an aliquot as recorded and its custody append-only. They allow an aliquot only from a sample whose receipt is accepted and which was not disposed of, into a storage location in use, identified as the sample's reference and `-A` with its number. An aliquot ends once, and is withdrawn only before any move. A storage location that holds an aliquot still stored is not retired.
- Audit actions `aliquot.taken`, `aliquot.moved`, `aliquot.used_up`, `aliquot.disposed` and `aliquot.withdrawn`.
- A storage excursion now finds the aliquots held at its location, holds the QC disposition of their lot while it awaits review, offers their lots to its impact assessment, and freezes them under a new `aliquots` key in its `stability.storage-excursion/1` evidence. Evidence frozen before has no such key. An aliquot found by an excursion awaiting review is not withdrawn.
- New label kind `aliquot`; the Scan page finds aliquot identifiers. The lot record export adds the sections `sample_aliquots` and `aliquot_custody`.
