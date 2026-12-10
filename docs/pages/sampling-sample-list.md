---
title: Sampling: Samples
urls: sampling:sample_list
views: sampling.sample_views.sample_list
templates: ops/list.html
models: quality.Sample, sampling.SampleAliquot, sampling.SampleReceipt, sampling.SampleCustody, stability.StorageLocation
reviewed: 2026-12-10
summary: The samples of lots with their handling in the laboratory: not received, awaiting quality assessment of the receipt, received, rejected on receipt or disposed of, and where each is kept.
---

## Common tasks
### Find a sample
1. Type a sample reference, an aliquot identifier or a lot number in [[Search]] and select [[Apply]].
2. Select the sample to open its record.
### Find receipts that quality must assess
1. Choose [[Awaiting quality assessment]] in [[Status]] and select [[Apply]].
2. Open a sample and select [[Assess receipt]]. Only quality users who did not receive or sample it can sign.
### See what is kept in one place
1. Choose a place in [[Stored in]] and select [[Apply]].
### Find samples not yet received
1. Choose [[Not received]] in [[Status]] and select [[Apply]]. Open a sample and select [[Record receipt]] (analysts).
## Good to know
- A sample appears here once its sampling is recorded on its lot. The page has no button to add one.
- The [[Awaiting quality assessment]] filter lists only samples of lots still in Quarantine, the same as the QC flow queue "Sample receipts to assess".
- [[Stored in]] is where the latest move took the sample, else where it was put on receipt. A disposed sample has no place.
- Newest sampled first by default.

## Purpose

Follow every lot sample from sampling to disposal: whether it reached the laboratory, whether its receipt awaits quality's assessment, where it is kept and whether it was disposed of.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; others receive 403.
- The page has no actions. Each sample opens its own record, where the actions are.

## Layout

- **Section tabs**: Lots, Samples, Sampling plans.
- **Header**: title "Sampling" and the introduction "The samples of lots: their receipt in the laboratory, a receipt that awaits quality assessment, the aliquots taken from each, where each is kept and its disposal."
- **Filter bar**: **Search**, **Status**, **Stored in**, **Apply** and clear.
- **Table**: Sample (link), Lot (link to the lot's requirements and sampling page), Status, Stored in (link to the storage location), Sampled, Received. Sample, Lot, Sampled and Received sort.
- **Empty state**: "A sample appears here once its sampling is recorded on its lot."

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Sample link | Row exists | Any viewer | Opens the sample record |
| Lot link | Row exists | Any viewer | Opens the lot's requirements and sampling page |
| Stored in link | The sample is in a location | Any viewer | Opens the storage location |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | `Sample.reference`, `Lot.number`, `SampleAliquot.identifier` | Text, max 100 | No | Case-insensitive contains match on the sample reference, the lot number or the identifier of any aliquot of the sample (a withdrawn one too) |
| Status | derived | Not received, Awaiting quality assessment, Received, Rejected on receipt, Disposed of | No | Filters on the sample's handling |
| Stored in | derived | Choice of every storage location, by code | No | Filters on the sample's current place |
| Sample | `Sample.reference` | Text | — | Opens the record |
| Lot | `Lot.number` | Text | — | Opens the lot |
| Status | derived | Label | — | Handling of the sample, as for the Status filter |
| Sampled | `Sample.collected_at` | Date and time | — | When it was collected |
| Received | `SampleReceipt.received_at` | Date and time | — | Blank until received |

## Rules and hidden logic

- **Status**: Disposed of once a disposal is recorded; otherwise Not received without a receipt, Awaiting quality assessment for a receipt that found a deviation and is not yet assessed, Rejected on receipt after a rejection, else Received (as recorded, or accepted by quality).
- **Awaiting quality assessment filter**: also limited to lots in Quarantine, because a receipt is assessed only then.
- **Stored in**: the destination of the latest move, else the place of the receipt; none when never received or disposed of.
- **Order**: sampled, newest first; sort keys sample, lot, sampled and received. Paged with rows per page.
- Reading is open to every role above; the actions are checked on the pages they open.

## Related pages

- [Lots](/sampling/)
- [Sampling plans](/sampling/plans/)
- Sample record, Lot requirements and sampling
- [Storage locations](/stability/locations/)
- [QC flow](/flow/) (the queue "Sample receipts to assess")
