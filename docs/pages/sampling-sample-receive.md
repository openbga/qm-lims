---
title: Record receipt
urls: sampling:sample_receive
views: sampling.sample_views.sample_receive
templates: catalog/form.html
models: sampling.SampleReceipt, quality.Sample, stability.StorageLocation, core.AuditEvent
reviewed: 2026-12-14
summary: Record that a lot sample reached the laboratory, what the checks on receipt found and where it was put. A check that finds something unexpected is a deviation that quality assesses before the sample takes tests.
---

## Common tasks
### Record a sample that arrived as expected
1. Check the time in [[Received at]] and enter the [[Quantity received]].
2. Answer the three checks and choose the [[Storage condition in transport]].
3. Choose the place in [[Stored in]] and select [[Record receipt]].
### Record a sample with a deviation
1. Answer [[No]] to the check that failed, or choose [[Not kept]] for the condition.
2. Describe what was found in [[Observations]], then select [[Record receipt]].
3. The sample awaits quality's assessment before it takes tests.
### Back out
1. Select [[Cancel]]. Nothing is recorded.
## Good to know
- Use each container sample’s label and quantity. Rejection of an individual blocks QC even when enough other containers have been sampled.
- Record the receipt before the sample's first tests. A sample with tests cannot be received afterwards.
- Every check must be answered. An unanswered check is an error, never No.
- Your name is kept as the receiver. You then cannot assess this receipt, nor sign the lot's QC disposition.
- A receipt cannot be edited. A deviation is settled only by quality's signed assessment.

## Purpose

Record the receipt of a lot sample in the laboratory before its first tests: when, how much, what the checks found and where it is kept.

## Who can use it

- Sign-in required. Analyst role only; others, including quality, receive 403.
- An account holding only the Admin role is refused (403). Admin plus the analyst role acts with that role only.
- If the receipt cannot be recorded you are returned to the sample with an error (see Rules). An unknown sample returns 404.

## Layout

- Breadcrumbs (Samples, the sample, Record receipt), title "Record receipt" and the introduction "Record the sample when it reaches the laboratory, before its first tests. A check that does not find what was expected is a deviation: quality assesses it with a signature, and the sample takes no tests until then."
- **Record**: Sample, Lot, Sampled (time and sampler), Amount sampled.
- **Form sections**: Receipt, Checks on receipt, Findings, Storage; **Cancel** and **Record receipt**. With JavaScript the form opens in the shared form dialog (large).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record receipt** | Always | Analyst | Saves the receipt. Every check as expected: "Receipt of <sample> recorded." A deviation: "Receipt of <sample> recorded. It awaits quality assessment before its tests." Returns to the sample record. Refusals appear as an error summary with your entries kept |
| **Cancel** | Always | Analyst | Returns to the sample record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Received at (time zone) | `SampleReceipt.received_at` | Date and time, default now | Yes | Not before the sample was sampled; not in the future |
| Quantity received | `SampleReceipt.quantity` | Decimal in the sampling record's unit, more than zero, 4 decimals | Yes | Amount that arrived |
| The label matches the sampling record | `SampleReceipt.identity_ok` | Yes or No | Yes | Lot number, sample reference and containers on the label are the ones recorded |
| The container is intact and closed | `SampleReceipt.container_ok` | Yes or No | Yes | |
| There is enough for the tests | `SampleReceipt.quantity_ok` | Yes or No | Yes | |
| Storage condition in transport | `SampleReceipt.condition` | Kept, Not kept, No condition stated | Yes | Whether the condition stated for the material was kept on the way |
| Temperature on receipt | `SampleReceipt.temperature` | Decimal, °C | No | Where the laboratory measures it |
| Observations | `SampleReceipt.observations` | Text, max 2000 | When a check did not find what was expected | What was found |
| Stored in | `SampleReceipt.location` | Choice: storage locations in use | Yes | Where the sample is put |

## Rules and hidden logic

- **Deviation**: a check answered No, or the condition Not kept. Then Observations are required ("Describe what the checks on receipt found.") and the receipt is Awaiting quality assessment. Otherwise it is accepted as recorded. Not stated is not a deviation.
- **Refusals before the form** (error on the sample record): "Lot <number> is no longer in quarantine; its samples are not received now.", "The receipt of sample <ref> is already recorded.", "Sample <ref> has no sampling record. Record its sampling first.", "Sample <ref> already has tests. A receipt is recorded before a sample's first tests."
- **Validations**: "A sample is not received before it was sampled.", "The time received cannot be in the future.", "Enter the quantity received, more than zero.", "Storage location <code> is retired."
- **Effect**: the receipt, the lot's revision rising by 1 (a disposition page opened earlier goes stale) and event `sample.received` are written together under the lot lock. Not a signature: no PIN is asked.
- **Independence**: the receiver is among the lot's authors, who cannot sign its QC disposition, and cannot assess this receipt.
- **Effect on testing**: while the receipt awaits assessment, or after rejection, the sample takes no tests. A rule set with `sample_receipt` required also withholds the first tests until a receipt is recorded.

## Related pages

- Sample record (opened from here and returned to)
- [Samples](/sampling/samples/)
- Assess receipt
- [Storage locations](/stability/locations/)
