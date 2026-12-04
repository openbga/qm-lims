---
date: 2026-12-04
type: added
impact: high
title: Record the receipt of lot samples in the laboratory, store them and record their disposal
area: Sampling
link: sampling:sample_list
pr: 112
---
A lot's sample now has its own record under **Sampling › Samples**. An analyst records its **Record receipt** before its first tests: when it arrived, the quantity received, the checks on receipt and the storage location it was put in. A check that does not find what was expected is a deviation. A quality person who neither received nor sampled the sample then signs **Assess receipt**, accepting it for testing or rejecting it. The sample takes no tests until quality accepts it. A rejected sample answers for nothing in the lot's testing, and the lot is sampled again. Received samples are moved between storage locations and disposed of once their lot is decided. An approved rule set may require the receipt before a sample's first tests.

## Technical notes
- Migration `sampling.0006_sample_receipt` adds the `SampleReceipt` and `SampleCustody` tables. Database guards keep a receipt as recorded apart from the signed decision of one awaiting assessment, keep custody records append-only, add nothing to a sample disposed of and move a sample only to a storage location in use. They also refuse to retire a storage location that holds a lot sample not disposed of; this last guard is a trigger on `stability_storagelocation`.
- New setting `SAMPLING_TESTING` (default `config.integrations.SampleTesting`) tells the sampling module whether a sample has tests and which investigations are open on its lot. The requirement provider gains the optional methods `sample_refusal(sample, tested)` and `samples_out_of_testing(lot)`.
- Rule set policies accept the optional key `sample_receipt` with the value `required`.
- New audit actions: `sample.received`, `sample.moved` and `sample.disposed`. The assessment is signed with the meaning `accepted` or `rejected` on `sampling.samplereceipt`.
- Whoever receives a sample counts as an author of the lot's data and does not sign its QC disposition. A receipt awaiting assessment holds the disposition, and so does a lot whose every sample was rejected.
- The lot record export adds the sections `sample_receipts` and `sample_custody`.
