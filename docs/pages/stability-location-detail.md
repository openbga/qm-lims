---
title: Storage location record
urls: stability:location_detail
views: stability.storage_views.location_detail
templates: ops/record.html
models: stability.StorageLocation, sampling.SampleAliquot, stability.ReserveSample, stability.StorageExcursion, core.AuditEvent
reviewed: 2026-12-20
summary: One storage location: the condition it keeps, its equipment, the retained reserve samples, lot samples and aliquots held there now, and its history. Quality can retire it once it holds none.
---

## Common tasks
### See which reserve samples are held here
1. Read [[Reserve samples held here]]. Select a reserve to open its record.
### See which lot samples are held here
1. Read [[Lot samples held here]] and [[Aliquots held here]]. Select a record to open it.
### Retire the location
1. Move its samples and aliquots elsewhere first, or record the disposal of lot samples and how aliquots ended. While any is held, the header says why.
2. Open [[More]] and select [[Retire]]. Only quality users see it, and only while the location is in use.
### Print a label for the location
1. Select [[Print label]] and print the PDF from the browser. It shows the code, name, condition and equipment.
### Record or check an excursion at the location
1. Select [[Record excursion]] when the monitoring system shows the location outside its condition. Analysts, reviewers and quality users see it.
2. Read [[Storage excursions]] for the latest ones here, and [[History]] at the foot for who recorded and retired the location.
## Good to know
- The reserves, lot samples and aliquots listed are those whose current place is this location, after any moves. Disposed or ended ones are not listed.
- [[Storage excursions]] lists the latest 20 excursions recorded here, withdrawn ones too. One awaiting review holds back the QC disposition of a lot whose sample it held.
- A location holding a retained reserve, a lot sample not disposed of or an aliquot not ended cannot be retired. A refused retirement leaves the location as it was.
- A retired location stays on record, with the custody records that name it. Nothing is placed or moved there afterwards.
- The location itself is never edited. Only its retirement changes it, and that raises the revision.

## Purpose

Show one storage location, what it holds and its storage excursions, and give quality the way to retire it.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403. An unknown location returns 404.
- **Retire** is shown to Quality only; the server checks again.
- **Record excursion** is shown to Analyst, Reviewer and Quality, whatever the state of the location.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action buttons.

## Layout

- **Header**: breadcrumbs (Storage locations, the code), title (the location's name), identifier (code), status (In use or Retired), the muted line "Revision <n>" and the actions.
- **Details**: Storage condition; Equipment (asset ID linking to the equipment, description under it); Reserve samples held (count); Lot samples held (count); Aliquots held (count); Recorded by; Recorded; Retired (when).
- **Reserve samples held here**: Reserve (links to the record), Lot (links to the lot), Left (with unit), Retained (date). Empty state: "No retained reserve sample is held here."
- **Lot samples held here**: Sample (links to the sample record), Lot (links to the lot record), Status (as on the sample list), Received. Empty state: "No lot sample is held here."
- **Aliquots held here**: Aliquot (links to the aliquot record, its purpose under it), Lot (links to the lot record), Quantity, Taken. Empty state: "No aliquot of a lot sample is held here."
- **Storage excursions**: the latest 20 excursions at this location, newest first: Excursion (EXC-n, linking to the record, with what went outside under it), Began, Ended (hidden early; "Still going on" until recorded), Status. Empty state: "No excursion is recorded at this location." With 20 shown a note says "The latest 20; the list of storage excursions filters by location."
- **Signatures** and **History**: the audit events of this location, with reasons and actors.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Print label** | Always | Analyst, reviewer, quality, admin, auditor | Opens the label as a PDF to print: the location code, name, condition and equipment. Under More when the page already shows three secondary actions. Changes nothing |
| **Record excursion** | Always | Analyst, Reviewer, Quality | Opens the New storage excursion form with this location chosen |
| **Retire** (under More) | Location In use, no retained reserve, no lot sample and no aliquot held, and you are Quality | Quality | Opens the Retire form |
| "Move its reserve samples elsewhere before retiring it." or "Move its lot samples elsewhere, or record their disposal, before retiring it." or "Move its aliquots elsewhere, or record how they ended, before retiring it." (muted note) | Location In use, a retained reserve (first), a lot sample or an aliquot (last) is held, and you are Quality | Quality | No button; the note explains the refusal |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Storage condition | `StorageLocation.condition` | Text | — | The condition the location keeps |
| Equipment | `StorageLocation.equipment` | Link | — | Opens the equipment record |
| Reserve samples held | — | Count | — | Retained reserves currently here |
| Lot samples held | — | Count | — | Lot samples not disposed of currently here |
| Aliquots held | — | Count | — | Aliquots not ended (not used up, disposed of or withdrawn) currently here |
| Recorded by / Recorded | `StorageLocation.created_by`, `.created_at` | User, time | — | Who and when |
| Retired | `StorageLocation.retired_at` | Time | — | Shown once retired |
| Retained | `ReserveSample.retained_on` | Date | — | The day the reserve was retained, even if it moved here later |
| Left | — | Decimal with unit | — | Retained quantity less every withdrawal |

## Rules and hidden logic

- Retention dates for reserves held here use the laboratory’s date format, as on each reserve record.
- **Held reserves**: retained reserves whose latest move, or placement when none, is this location; ordered by identifier.
- **Held lot samples**: samples whose latest move, or place of receipt when none, is this location and that were not disposed of; ordered by reference.
- **Held aliquots**: aliquots whose latest move, or place put when taken, is this location and that are not ended; ordered by identifier.
- **Retirement**: see the Retire page; the server refuses it again while any retained reserve, lot sample or aliquot is held.
- **Immutable**: no edit exists; the record is fixed apart from retirement.

## Related pages

- [Storage excursions](/stability/excursions/) (and the excursion record each row opens)
- [Scan](/scan/)
- [Storage locations](/stability/locations/)
- Retire (a form opened from here)
- Reserve sample record, Sample record, Aliquot record, Lot record, Equipment record (links from here)
