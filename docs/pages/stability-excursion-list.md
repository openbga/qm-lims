---
title: Storage excursions
urls: stability:excursion_list
views: stability.excursion_views.excursion_list
templates: ops/list.html
models: stability.StorageExcursion, stability.StorageLocation
reviewed: 2026-12-07
summary: Every time a storage location was outside the condition it keeps, newest first, with its status. Find an excursion, open it or record a new one.
---

## Common tasks

### Find an excursion

1. Type part of a location code or name, an evidence reference, a word of the description or a number such as EXC-12 in [[Search]].
2. Choose a [[Status]] or a [[Location]], then select [[Apply]].
3. Select the excursion to open its record.

### Record an excursion

1. Select [[New storage excursion]]. It shows to analysts, reviewers and quality users.
2. Fill in the form on that page and select [[Record excursion]].

### See which excursions wait for review

1. Choose Awaiting review in [[Status]] and select [[Apply]].
2. Open one to read the records it held and, as a quality person who did not record it, conclude it.

## Good to know

- An excursion that awaits review holds back the QC disposition of a lot whose sample or aliquot it held and the acceptance of a stability pull it affected, until quality concludes or withdraws it.
- [[Ended]] shows Still going on until the end is recorded. An excursion cannot be concluded before then.
- A concluded excursion shows No effect or Effect assessed. A withdrawn one stays in the list and holds nothing back.
- The list is ordered by when the excursion began, newest first, unless you sort by Location.

## Purpose

The register of storage excursions: times a refrigerator, freezer, room or chamber was outside the condition it keeps, from the alarm or report of the monitoring system, each awaiting or having had the review of quality.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; others receive 403.
- **New storage excursion** is shown to Analyst, Reviewer and Quality; the server refuses others with 403. An account holding only Admin or Auditor can read the list but sees no button.

## Layout

- **Section tabs**: the Stability and retention tabs with **Excursions** highlighted, after Storage.
- **Header**: title "Storage excursions", an introduction (times a storage location was outside the condition it keeps, that each lists the samples, aliquots, reserve samples and stability pulls held there during it, and that while it awaits review the QC disposition of a lot whose sample or aliquot it held and the acceptance of a stability pull it affected are refused) and the **New storage excursion** button.
- **Toolbar**: **Search**, **Status** (All, Awaiting review, Concluded, Withdrawn), **Location** (every storage location by code), **Apply**, **Clear all**.
- **Table**: Excursion (EXC-n, linking to the record), Location (code, with the storage condition under it), Began, Ended (hidden early on narrow panels; "Still going on" in red until the end is recorded), What went outside (hidden early; for example "Temperature · 12.500 °C"), Status. Sort by Location or Began.
- **Empty state**: "No records yet" with "Record a time a refrigerator, freezer, room or chamber was outside the condition it keeps, from the alarm or report of the monitoring system."; "Nothing matches these filters".

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New storage excursion** | Your role can record one | Analyst, Reviewer, Quality | Opens the New storage excursion form |
| **Apply** / **Clear all** | Always / when a filter is set | Any reader | Reloads the list with or without the filter |
| Column header, pager | Always | Any reader | Sorts or pages |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Excursion | `StorageExcursion.pk` | EXC-n, link | — | Opens the record |
| Location | `StorageExcursion.location` | Code, with the condition it keeps | — | The storage location |
| Began / Ended | `StorageExcursion.started_at`, `.ended_at` | Date and time | — | When it began and ended |
| What went outside | `StorageExcursion.parameter`, `.extreme`, `.unit` | Text | — | Temperature, Relative humidity or Another condition, with the most extreme reading when one was recorded |
| Status | `StorageExcursion.state`, `.outcome` | Awaiting review, No effect, Effect assessed or Withdrawn | — | Concluded excursions show their conclusion |

## Rules and hidden logic

- **Search** matches the location code or name, the description and the evidence reference (contains, case-insensitive); text such as EXC-12 or 12 also matches that excursion number.
- **Filters and order**: Status filters on state, Location on the storage location. Default order is Began, newest first; Location sorts by code, then by when it began. Filters and sort live in the address.
- **Gate**: the excursions listed as Awaiting review hold back QC disposition and pull acceptance (see the record).
- **Permissions**: reading needs a stability reading role; recording needs Analyst, Reviewer or Quality.

## Related pages

- Storage excursion record (open a row)
- New storage excursion
- [Storage locations](/stability/locations/)
- [Stability and retention](/stability/)
