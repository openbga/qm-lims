---
title: Aliquot record
urls: sampling:aliquot_detail
views: sampling.aliquot_views.aliquot_detail
templates: ops/record.html
models: sampling.SamplePreparation, sampling.SampleAliquot, sampling.AliquotCustody, quality.Sample, stability.StorageLocation, stability.StorageExcursion, core.AuditEvent
reviewed: 2026-12-28
summary: One aliquot of a lot sample: how much, when and for what, where it is stored, its custody from taking to its end, and storage excursions that touched it.
---

## Common tasks
### Take an aliquot from it
1. Open [[More]] and select [[Take aliquot]]. It shows to analysts and quality users while the aliquot is stored and something is left of it.
2. Complete the form; the new aliquot then appears under [[Aliquots]].
### Record preparation or move the aliquot
1. To record work on this aliquot, an analyst can open [[More]] and select [[Record preparation]].
2. Select [[Move]] once the aliquot is in its new place. It shows to analysts and quality users while the aliquot is stored.
### Record that it is used up
1. Select [[Record used up]] when nothing is left: used in tests, or sent to be tested elsewhere.
### Dispose of or withdraw the aliquot
1. Open [[More]] and select [[Dispose of]]. When something blocks it, the header names the reason instead.
2. For an entry made in error, open [[More]] and select [[Withdraw]]. Moves, current preparations, test use, portions taken from it and pending excursions can block withdrawal.
### Print a label for the container
1. Select [[Print label]] and print the PDF from the browser.

## Good to know
- An aliquot ends once, when used up, disposed of or withdrawn. Existing preparation records can still be corrected while the lot stays in quarantine.
- Disposal waits while the lot is in Quarantine, an investigation is open on the lot or a hold is active on it, because tests may be repeated.
- [[Left after aliquots and tests]] is the quantity taken less the aliquots taken from this one and what tests used from it. A withdrawn aliquot or use counts as left again.
- A withdrawn aliquot stays on record. Its quantity counts as left of the sample, or of the aliquot it was taken from, again.
- A storage excursion at a place the aliquot was held appears under [[Storage excursions]]. While it awaits review, the lot's QC disposition is refused.

## Purpose

Show the handling of one aliquot from taking to its end, and give access to its moves and how it ends.

## Who can use it

- Only analysts can record a preparation. All readers can open existing preparation records.
- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; others receive 403. An unknown aliquot returns 404.
- **Take aliquot**, **Move**, **Record used up**, **Dispose of** and **Withdraw**: Analyst and Quality. The server checks again.
- An admin can read the record and print its label. Changing the record requires a laboratory role. The server refuses unauthorized changes (403).

## Layout

- **Header**: breadcrumbs (Samples, the sample, the aliquots it descends from, the aliquot), title "Aliquot of <what it was taken from>" (the sample reference, or the identifier of the aliquot it was taken from), the identifier, the status (Stored, Used up, Disposed of or Withdrawn) and the actions.
- **Notice** (withdrawn only): "Withdrawn. This aliquot was recorded in error. Its quantity counts as left of sample <ref> (or aliquot <id>, when it was taken from an aliquot) again; the record stays."
- **Details**: Sample (link), Taken from (link; only for an aliquot taken from another aliquot), Lot (link), Material, Quantity taken, Left after aliquots and tests (while Stored or Used up), Taken (time and person), What it is for, Container, Stored in (link; blank once ended), and once ended the step (Used up, Disposed of or Withdrawn, with time and person), for a disposal How, and the Reason written for that step.
- **Custody**: Recorded, Step, From, To or how, Reason (left out where the table does not fit the window), By. The first row is "Taken" with the purpose; then each move and the ending in order.
- **Aliquots** (always, under Custody): the aliquots taken from this one, with Aliquot (link), Quantity, What it is for, Status, Stored in and Taken. Empty state: "No aliquot was taken from this aliquot."
- **Preparations** appears when there is a record for this aliquot. It lists Preparation (link), Status, Source, Procedure with version and Prepared with time and preparer. Newest entries come first, including corrections and withdrawals.
- **Used by tests** (always, under Custody): Test (T-n link with its code), Quantity, Used (time and person), Status (Used, or Withdrawn for a use recorded in error) and Note. Empty state: "No test recorded a quantity used from this aliquot."
- **Storage excursions** (only when an excursion that is not withdrawn was at a place the aliquot was held while it was there): Excursion, Location, Began, Status. While the lot is in quarantine and one awaits review, the note says "The lot's QC disposition waits for the review of an excursion awaiting it."
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record used up** (primary) | Stored | Analyst, Quality | Opens the Record used up form |
| **Take aliquot** (under More) | Stored and something is left after aliquots and tests (and a new identifier still fits) | Analyst, Quality | Opens the Take aliquot form for this aliquot |
| **Record preparation** under **More** | Lot in quarantine, receipt accepted and the aliquot is stored with material left | Analyst | Opens a new preparation on this aliquot |
| **Preparation** | An entry exists | All readers | Opens that entry with the work, reason and links to adjacent entries |
| **Move** | Stored | Analyst, Quality | Opens the Move form |
| **Dispose of** (under More) | Stored and nothing blocks disposal | Analyst, Quality | Opens the Dispose of form |
| Disposal refusal note | Stored and something blocks disposal | Analyst, Quality | No button; "Disposal waits until the lot is decided." while the lot is in Quarantine, otherwise the first blocking reason |
| **Withdraw** (under More) | Stored, never moved, no current preparation, no test's use of it and no aliquot taken from it stands, and no storage excursion awaiting review found it | Analyst, Quality | Opens the Withdraw form |
| **Print label** | Always | Analyst, reviewer, quality, admin, auditor | Opens the aliquot label as a PDF: material, lot, sample, quantity, when and by whom, what it is for and its status once ended. Changes nothing |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Sample | `SampleAliquot.sample` | Link | — | The sample it was taken from |
| Quantity taken | `SampleAliquot.quantity`, `.quantity_unit` | Decimal with unit | — | As recorded |
| Taken | `SampleAliquot.taken_at`, `.taken_by` | Time, user | — | When and who recorded it |
| What it is for | `SampleAliquot.purpose` | Text | — | The tests or laboratory it was taken for |
| Container | `SampleAliquot.container` | Text | — | Blank when not given |
| Stored in | `SampleAliquot.location`, `AliquotCustody.to_location` | Link | — | Latest move, else where it was put; blank once ended |
| Taken from | `SampleAliquot.parent` | Link | — | The aliquot it was taken from; shown only when it was taken from an aliquot |
| Preparations | `SamplePreparation.id`, `.withdrawn`, `.corrected_by`, `.sample`, `.aliquot`, `.procedure`, `.procedure_version`, `.prepared_at`, `.prepared_by` | Links, state, source, text, time, user | — | Each entry shows Current, Superseded or Withdrawn |
| Left after aliquots and tests | `SampleAliquot.quantity` | Decimal with unit | — | Quantity taken less the aliquots taken from it and the uses by tests that stand, in the unit taken; withdrawn ones left out; shown while Stored or Used up |
| Ending, How and Reason | `AliquotCustody.kind`, `.recorded_at`, `.method`, `.reason` | Step, time, text | — | Shown once ended; How only for a disposal |

## Rules and hidden logic

- A preparation leaves the quantity unchanged. Anyone recording, correcting or withdrawing one counts as a lot author. Each preparation has its own history.
- **Status**: Stored until a custody step of kind Used up, Disposed of or Withdrawn exists; there is at most one.
- **Disposal blockers**: the lot in Quarantine; each open investigation of the lot; each active hold on the lot. An ended aliquot takes no further step.
- **Withdraw** is offered only when there is no current preparation and the aliquot was never moved ("Aliquot <id> was moved, so it exists: record it used up or dispose of it."), no test's use of it stands ("T-n used aliquot <id>, so it exists: record it used up or dispose of it."), no aliquot taken from it stands ("Aliquot <child> was taken from aliquot <id>, so it exists: record it used up or dispose of it.") and no storage excursion awaiting review found it.
- **Immutable**: no edit exists; every step is appended and audited with a reason.

## Related pages

- Record preparation, Sample preparation
- Sample record, the test that used it (from Used by tests), the lot's sampling page, Storage excursion record (links from here)
- Take aliquot, Move, Record used up, Dispose of, Withdraw (opened from here)
- [Samples](/sampling/samples/)
- [Scan](/scan/)
- [Storage locations](/stability/locations/)
