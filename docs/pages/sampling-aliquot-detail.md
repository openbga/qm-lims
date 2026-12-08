---
title: Aliquot record
urls: sampling:aliquot_detail
views: sampling.aliquot_views.aliquot_detail
templates: ops/record.html
models: sampling.SampleAliquot, sampling.AliquotCustody, quality.Sample, stability.StorageLocation, stability.StorageExcursion, core.AuditEvent
reviewed: 2026-12-07
summary: One aliquot of a lot sample: how much, when and for what, where it is stored, its custody from taking to its end, and storage excursions that touched it.
---

## Common tasks
### Move the aliquot
1. Select [[Move]] once the aliquot is in its new place. It shows to analysts and quality users while the aliquot is stored.
### Record that it is used up
1. Select [[Record used up]] when nothing is left: used in tests, or sent to be tested elsewhere.
### Dispose of the aliquot
1. Open [[More]] and select [[Dispose of]]. When something blocks it, the header names the reason instead.
### Withdraw an aliquot recorded in error
1. Open [[More]] and select [[Withdraw]]. It shows only until the aliquot has been moved, and not while a test's use of it stands or an excursion awaiting review found it.
### Print a label for the container
1. Select [[Print label]] and print the PDF from the browser. It may sit under [[More]].

## Good to know
- An aliquot ends once: used up, disposed of or withdrawn. Nothing more is recorded on it afterwards, and it leaves its place.
- Disposal waits while the lot is in Quarantine, an investigation is open on the lot or a hold is active on it, because tests may be repeated.
- [[Left after tests]] is the quantity taken less what tests used from this aliquot. A test's use that was withdrawn counts as left again.
- A withdrawn aliquot stays on record; its quantity counts as left of the sample again.
- A storage excursion at a place the aliquot was held appears under [[Storage excursions]]. While it awaits review, the lot's QC disposition is refused.

## Purpose

Show the handling of one aliquot from taking to its end, and give access to its moves and how it ends.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; others receive 403. An unknown aliquot returns 404.
- **Move**, **Record used up**, **Dispose of** and **Withdraw**: Analyst and Quality. The server checks again.
- An account holding only the Admin role sees no action buttons except **Print label**, and the server refuses every action (403).

## Layout

- **Header**: breadcrumbs (Samples, the sample, the aliquot), title "Aliquot of <sample reference>", the identifier, the status (Stored, Used up, Disposed of or Withdrawn) and the actions.
- **Notice** (withdrawn only): "Withdrawn. This aliquot was recorded in error. Its quantity counts as left of sample <ref> again; the record stays."
- **Details**: Sample (link), Lot (link), Material, Quantity taken, Left after tests (while Stored or Used up), Taken (time and person), What it is for, Container, Stored in (link; blank once ended), and once ended the step (Used up, Disposed of or Withdrawn, with time and person) and, for a disposal, How.
- **Custody**: Recorded, Step, From, To or how, Reason, By. The first row is "Taken" with the purpose; then each move and the ending in order.
- **Used by tests** (always, under Custody): Test (T-n link with its code), Quantity, Used (time and person), Status (Used, or Withdrawn for a use recorded in error) and Note. Empty state: "No test recorded a quantity used from this aliquot."
- **Storage excursions** (only when an excursion that is not withdrawn was at a place the aliquot was held while it was there): Excursion, Location, Began, Status. While the lot is in quarantine and one awaits review, the note says "The lot's QC disposition waits for the review of an excursion awaiting it."

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record used up** (primary) | Stored | Analyst, Quality | Opens the Record used up form |
| **Move** | Stored | Analyst, Quality | Opens the Move form |
| **Dispose of** (under More) | Stored and nothing blocks disposal | Analyst, Quality | Opens the Dispose of form |
| Disposal refusal note | Stored and something blocks disposal | Analyst, Quality | No button; "Disposal waits until the lot is decided." while the lot is in Quarantine, otherwise the first blocking reason |
| **Withdraw** (under More) | Stored, never moved, no test's use of it stands and no storage excursion awaiting review found it | Analyst, Quality | Opens the Withdraw form |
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
| Left after tests | `SampleAliquot.quantity` | Decimal with unit | — | Quantity taken less the uses by tests that stand, in the unit taken; shown while Stored or Used up |
| Ending and How | `AliquotCustody.kind`, `.recorded_at`, `.method` | Step, time, text | — | Shown once ended |

## Rules and hidden logic

- **Status**: Stored until a custody step of kind Used up, Disposed of or Withdrawn exists; there is at most one.
- **Disposal blockers**: the lot in Quarantine; each open investigation of the lot; each active hold on the lot. An ended aliquot takes no further step.
- **Withdraw** is offered only when the aliquot was never moved ("Aliquot <id> was moved, so it exists: record it used up or dispose of it."), no test's use of it stands ("T-n used aliquot <id>, so it exists: record it used up or dispose of it.") and no storage excursion awaiting review found it.
- **Immutable**: no edit exists; every step is appended and audited with a reason.

## Related pages

- Sample record, the test that used it (from Used by tests), the lot's sampling page, Storage excursion record (links from here)
- Move, Record used up, Dispose of, Withdraw (opened from here)
- [Samples](/sampling/samples/)
- [Scan](/scan/)
- [Storage locations](/stability/locations/)
