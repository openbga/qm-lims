---
title: New storage excursion
urls: stability:excursion_new
views: stability.excursion_views.excursion_new
templates: ops/form.html
models: stability.StorageExcursion, stability.StorageLocation, core.AuditEvent
reviewed: 2026-12-07
summary: Record a time a storage location was outside the condition it keeps, with the evidence of the monitoring system. Analysts, reviewers and quality users. Quality then reviews it.
---

## Common tasks

### Record an excursion

1. Choose the [[Storage location]], enter when it began (the Began field) and choose [[What went outside]].
2. Enter the [[Most extreme reading]], [[What happened]], the [[Monitoring system]] and the [[Evidence reference]].
3. Select [[Record excursion]]. The record opens and awaits review.

### Record one that is still going on

1. Leave the Ended field empty and select [[Record excursion]].
2. When the location is back within its condition, select [[Record end]] on the excursion record.

### Record one from a location's record

1. On the storage location record, select [[Record excursion]]. The location is filled in.

## Good to know

- Once recorded, an excursion cannot be edited; only its end can be added, once. A mistaken one is withdrawn by a quality person.
- You can record the end of an excursion you recorded, but then you cannot review it. Another quality person concludes it.
- While it awaits review, the QC disposition of a lot whose sample or aliquot it held and the acceptance of a stability pull it affected are refused.
- One excursion covers one time outside the condition. A time that overlaps another excursion at the same location is refused.

## Purpose

Record a storage excursion with what the monitoring system shows. The system then finds the lot samples, aliquots, reserve samples and stability pulls held at the location during it, for quality to review.

## Who can use it

- Sign-in required. Roles: Analyst, Reviewer, Quality; others, and an account holding only Admin, receive 403.
- Opened from a storage location record, **Record excursion** fills in that location (`?location=`).

## Layout

- Breadcrumbs (Storage excursions, New storage excursion), title "New storage excursion", the introduction ("Record what the monitoring system shows: when the location went outside the condition it keeps, what went outside and how far, and the alarm or report. It cannot be changed once recorded, apart from its end." and the note that an excursion awaiting review holds back QC disposition and pull acceptance), the form, **Cancel** and **Record excursion**. With JavaScript it opens in the shared form dialog (large).
- The times are entered in the laboratory's time zone, shown in the labels.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record excursion** | Always | Analyst, Reviewer, Quality | Records EXC-n, awaiting review; shows "EXC-n recorded; it awaits review." and opens its record |
| **Cancel** | Always | Any | Returns to the list of storage excursions |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Storage location | `StorageExcursion.location` | Choice of locations by code | Yes | The room, cabinet, refrigerator, freezer or chamber that was outside the condition it keeps |
| Began (time zone) | `StorageExcursion.started_at` | Date and time | Yes | When it began |
| Ended (time zone) | `StorageExcursion.ended_at` | Date and time | No | Leave empty while it goes on; record the end once it is back within the condition |
| What went outside | `StorageExcursion.parameter` | Temperature, Relative humidity, Another condition | Yes | Decides the unit of the reading |
| Most extreme reading | `StorageExcursion.extreme` | Decimal, up to 3 places; °C or % RH | Temperature and humidity | The highest or lowest value the monitoring system recorded; optional for another condition |
| Unit of the reading | `StorageExcursion.unit` | Text, max 20 | With a reading for another condition | For another condition only, for example lux |
| What happened | `StorageExcursion.description` | Text, max 4000 | Yes | How it was found, the cause if known and what the monitoring record shows; also the audit reason |
| Action taken | `StorageExcursion.immediate_action` | Text, max 4000 | No | For example: door closed, samples moved to another location, service called |
| Monitoring system | `StorageExcursion.monitoring_system` | Text, max 200 | Yes | The system, data logger or sensor whose record shows it |
| Evidence reference | `StorageExcursion.monitoring_reference` | Text, max 200 | Yes | The alarm, report or export that shows it |
| Evidence link | `StorageExcursion.monitoring_url` | Web address | No | Where the report or export is kept |

## Rules and hidden logic

- **Times**: "An excursion cannot begin in the future."; "Record the end once it has happened; leave it empty meanwhile."; "The excursion ends after it begins."
- **Overlap**, checked under a lock on the location: "EXC-n at <code> already covers part of this time. Record one excursion for one time outside the condition." Withdrawn excursions are not counted.
- **Reading**: for Temperature and Relative humidity the reading is required ("Enter the most extreme reading.") and the unit is fixed (°C, % RH). For another condition a reading needs its unit ("Give the unit of the reading.").
- **Required text**: "Say what happened and how it was found."; "Name the monitoring system that shows the excursion."; "Give the reference of its alarm, report or export."
- **Effect**: the excursion is created Awaiting review at revision 1 and the audit event `excursion.recorded` is written with the description as reason, together. Not a signature: no PIN is asked.
- **Immutable**: what is recorded never changes afterwards, apart from the end (see Record end); a closed excursion never changes.

## Related pages

- [Storage excursions](/stability/excursions/)
- Storage location record (the Record excursion action)
- Storage excursion record (opens after recording)
