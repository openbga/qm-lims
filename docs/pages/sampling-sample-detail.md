---
title: Sample record
urls: sampling:sample_detail
views: sampling.sample_views.sample_detail
templates: ops/record.html
models: sampling.SamplePreparation, quality.Sample, sampling.SampleReceipt, sampling.SampleCustody, sampling.SampleAliquot, sampling.SamplingRecord, stability.StorageLocation, stability.StorageExcursion, core.AuditEvent, core.ElectronicSignature
reviewed: 2026-12-20
summary: One lot sample: its sampling, its receipt in the laboratory and what the checks found, the aliquots taken from it, where it is kept, its custody and its disposal. Quality signs the assessment of a receipt that found a deviation.
---

## Common tasks
### Record the receipt of the sample
1. Select [[Record receipt]]. It shows to analysts while the sample has no receipt and its receipt can still be recorded.
2. Complete the receipt on that page.
### Assess a receipt that found a deviation
1. Select [[Assess receipt]]. Only quality users see it, while the receipt awaits assessment.
2. Accept or reject the sample and sign with your PIN on that page.
### Move the sample
1. Select [[Move]] once the sample is in its new place. Analysts and quality users see it for a received sample that was not disposed of.
### Record preparation or take an aliquot
1. For work on the sample itself, an analyst can open [[More]] and select [[Record preparation]]. For work on an aliquot, open its record first.
2. To divide the sample, select [[Take aliquot]]. Analysts and quality users see it once the receipt is accepted, while the sample is not disposed of and something is left.
3. Complete the aliquot on that page. It then appears under [[Aliquots]].
### Dispose of the sample
1. Open [[More]] and select [[Dispose of]]. When something still blocks it, the header names the reason instead.
## Good to know
- A deviation on receipt holds the sample's tests and the lot's QC disposition until quality accepts it. A rejected individual container sample blocks release.
- Whoever received the sample, or sampled it, cannot assess its receipt, and cannot sign the lot's QC disposition, whatever roles they hold.
- [[Left after aliquots and tests]] is the quantity received less the aliquots taken from the sample itself and the tests' uses of it. Receipt, moves and disposal are never edited.
- A storage excursion that held the sample appears under [[Storage excursions]]. While it awaits review, the lot's QC disposition is refused.
- Disposal waits while the lot is in Quarantine, an investigation is open, a hold is active or an unaccepted stability pull uses the sample. A sample rejected on receipt waits only for the last two.

## Purpose

Show the handling of one lot sample in the laboratory, from receipt to disposal, and give access to the receipt, its assessment, moves and disposal.

## Who can use it

- Only analysts can record a preparation. All readers can open existing preparation records.
- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; others receive 403. An unknown sample returns 404.
- **Record receipt**: Analyst. **Assess receipt**: Quality. **Take aliquot**, **Move** and **Dispose of**: Analyst and Quality. The server checks again.
- An admin can read the record and print its label. Changing the record requires a laboratory role. The server refuses unauthorized changes (403).

## Layout

- **Header**: breadcrumbs (Samples, the sample), title "Sample of <lot number>", the sample reference, status (Not received, Awaiting quality assessment, Received, Rejected on receipt or Disposed of), the muted line "Receipt revision <n>" once received, and the actions.
- **Notice**: "Awaiting quality assessment" (what the checks found; the sample takes no tests until a quality person who neither received nor sampled it accepts it with a signature); "Rejected on receipt" (the sample takes no tests. The rejection of an individual container prevents QC release, another sample cannot replace it and the discrepancy goes to quality. Any other sample: sample the lot again); or "Receipt required" for an unreceived sample of a quarantined lot whose rule set requires the receipt before the first tests.
- **Details**: Lot (link); Sampled (time, sampler and location); Amount sampled; once received Received (time and receiver), Quantity received, Left after aliquots and tests (shown while the sample is Received, that is accepted and not disposed of), Checks on receipt, Temperature on receipt, Observations, Storage condition in transport and, once assessed, Assessed by quality; Stored in (link); once disposed Disposed of and How.
- **Custody**: Recorded, Step, From, To or how, Reason, By. Empty state: "Not received in the laboratory."
- **Aliquots** (once the sample has a receipt; the aliquots taken from its aliquots too, in lineage order: each aliquot, then those taken from it): Aliquot (link to its record), Quantity, What it is for, Status (Stored, Used up, Disposed of or Withdrawn), Stored in (link), Taken (time and person). Empty state: "No aliquot was taken from this sample."
- **Preparations** appears when there is a record for the sample or any of its aliquots. It lists Preparation (link), Status, Source, Procedure with version and Prepared with time and preparer. Newest entries come first, including corrections and withdrawals.
- **Used by tests** (only when a test used the sample or one of its aliquots): Test (T-n link with its code), Taken from (the sample reference or an aliquot identifier), Quantity, Used (time and person), Status (Used, or Withdrawn for a use recorded in error) and Note.
- **Storage excursions** (only when an excursion that is not withdrawn was at a place the sample was held while it was there): Excursion (EXC-n, linking to the record, with what went outside under it), Location, Began, Status. While the lot is in quarantine and one of them awaits review, the note says "The lot's QC disposition waits for the review of an excursion awaiting it."
- **Signatures** and **History**: the audit events and signatures of the sample, its receipt and its custody records.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record receipt** | No receipt and the receipt can be recorded now | Analyst | Opens the Record receipt form |
| **Assess receipt** | Receipt awaits quality assessment and you did not receive or sample it | Quality | Opens the signing page |
| Refusal note on the receipt | Receipt awaits assessment and you received or sampled the sample, or the lot left Quarantine | Quality | No button; the note says why |
| **Take aliquot** (primary) | Receipt accepted, sample not disposed of and a quantity is left | Analyst, Quality | Opens the Take aliquot form |
| **Record preparation** under **More** | Lot in quarantine, receipt accepted and the sample still has material on hand | Analyst | Opens a new preparation on this sample |
| **Preparation** | An entry exists | All readers | Opens that entry with the work, reason and links to adjacent entries |
| **Move** | Received and not disposed of | Analyst, Quality | Opens the Move form |
| **Print label** | Always | Analyst, reviewer, quality, admin, auditor | Opens the label as a PDF to print: the sample reference, material, lot, and the containers sampled (a count when the list is too long), when and by whom, and its status once rejected on receipt or disposed of. Under More when the page already shows three secondary actions. Changes nothing |
| **Dispose of** (under More) | Not disposed of and nothing blocks disposal | Analyst, Quality | Opens the Dispose of form |
| Disposal refusal note | Not disposed of and something blocks disposal | Analyst, Quality | No button; "Disposal waits until the lot is decided." while the lot is in Quarantine (unless the sample was rejected on receipt), otherwise the first blocking reason |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Lot | `Sample.lot` | Link | — | Opens the lot's requirements and sampling page |
| Sampled | `SamplingRecord.sampled_at`, `.sampled_by`, `.location` | Time, user, text | — | From the sample's current sampling record |
| Amount sampled | `SamplingRecord.quantity`, `.quantity_unit` | Decimal with unit | — | What was collected |
| Received | `SampleReceipt.received_at`, `.received_by` | Time, user | — | When it reached the laboratory and who recorded it |
| Quantity received | `SampleReceipt.quantity`, `.quantity_unit` | Decimal; the unit of the sampling record | — | As received |
| Preparations | `SamplePreparation.id`, `.withdrawn`, `.corrected_by`, `.sample`, `.aliquot`, `.procedure`, `.procedure_version`, `.prepared_at`, `.prepared_by` | Links, state, source, text, time, user | — | Each entry shows Current, Superseded or Withdrawn |
| Left after aliquots and tests | `SampleReceipt.quantity`, `SampleAliquot.quantity` | Decimal in the unit received | — | Quantity received less the aliquots taken from the sample itself and the uses by tests taken from it; withdrawn aliquots and uses left out. Uses of an aliquot, and aliquots taken from it, are deducted from that aliquot |
| Checks on receipt | `SampleReceipt.identity_ok`, `.container_ok`, `.quantity_ok`, `.condition` | Text | — | "Every check as expected", or what was not as expected |
| Temperature on receipt | `SampleReceipt.temperature` | Decimal, °C | — | Blank when not measured |
| Observations | `SampleReceipt.observations` | Text | — | What the checks found |
| Storage condition in transport | `SampleReceipt.condition` | Kept, Not kept, No condition stated | — | Whether the stated condition was kept on the way |
| Assessed by quality | `SampleReceipt.status`, `.decided_by`, `.decided_at` | Accepted or Rejected, user, time | — | Shown once quality has assessed the receipt |
| Stored in | `SampleReceipt.location`, `SampleCustody.to_location` | Link | — | Latest move, else the place of the receipt; blank once disposed of |
| Disposed of / How | `SampleCustody.recorded_at`, `.method` | Time, text | — | Shown once disposed of |
| Receipt revision | `SampleReceipt.revision` | Integer | — | Rises by 1 when quality assesses the receipt |

## Rules and hidden logic

- Recording, correcting or withdrawing a preparation makes you a lot author. You cannot sign the lot decision. The preparation record shows its own history.
- For an individual container, use the sample’s own label and quantity. Receipt, storage and aliquots apply to this sample. Rejection of an individual blocks QC even when enough other containers have been sampled.
- Individual samples show their container or composite members, the amount assigned to that sample, and storage at collection. The laboratory’s receipt starts its custody record. A later correction stays linked to the original sampling record.

- **Receipt can be recorded** only for a sample of a lot in Quarantine, with a sampling record, no receipt yet and no tests yet.
- **What is left** deducts aliquots and the quantities used directly by the lot’s own tests. A preparation leaves the amount unchanged.
- **Status**: Disposed of once disposed; otherwise Not received, Awaiting quality assessment, Rejected on receipt, or Received.
- **Disposal blockers**: already disposed of; for a sample not rejected on receipt, the lot in Quarantine and each open investigation of the lot; for every sample, each stability pull not yet accepted whose material it is, and each active hold on the lot that is not a hold on a reserve. A sample rejected on receipt is held only by such a pull or hold. A sample never received can be disposed of once nothing blocks it.
- **Aliquots**: taking one is refused when the sample was disposed of, not received, awaits quality assessment, was rejected on receipt, or nothing is left after aliquots and tests. A sample with aliquots can still be disposed of: its aliquots are not a blocker.
- **Custody**: the receipt is the first row, then each move and the disposal in order of recording.
- **Immutable**: no edit exists. Only the assessment of a receipt changes it.

## Related pages

- Record preparation, Sample preparation
- Storage excursion record (from the Storage excursions section)
- [Samples](/sampling/samples/)
- Lot requirements and sampling, Lot testing
- Record receipt, Assess receipt, Take aliquot, Move, Dispose of (opened from here)
- Aliquot record (from the Aliquots section)
- [Scan](/scan/)
- [Storage locations](/stability/locations/)
