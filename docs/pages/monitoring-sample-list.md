---
title: Monitoring samples
urls: monitoring:sample_list
views: monitoring.views.sample_list
templates: ops/list.html
models: monitoring.Sample, monitoring.Reading, monitoring.Point
reviewed: 2026-12-10
summary: Every sample taken at a monitoring point, with its state and any excursion among its readings. Find a sample, see what awaits readings or review, or log a new sample.
---

## Common tasks

### Find a sample

1. Type a sample number such as MS-12, or a word of the point code or area, in [[Search]].
2. Narrow the list with [[Status]] or [[Excursion]], then apply the filter.
3. Select the sample number to open the sample.

### See what needs work

1. Choose [[Awaiting readings]] in [[Status]] for samples whose readings an analyst still has to record.
2. Choose [[Awaiting review]] for samples a reviewer still has to sign.

### Log a sample

1. Select [[New sample]]. It shows only to analysts.
2. Fill in the form that opens.

## Good to know

- The Excursion column shows the worst current reading: beyond the action limit outranks beyond the alert level. A corrected reading no longer counts.
- A sample is judged by the limits in force when it was taken, whatever its state now.
- Choosing [[Beyond the alert level]] in [[Excursion]] keeps only samples with no reading beyond an action limit.
- Samples are never deleted.

## Purpose

The register of monitoring samples, newest taken first.

## Who can use it

- Sign-in required. Roles that can open it: analyst, reviewer, quality, admin and auditor. Others receive 403.
- **New sample** shows to the analyst role only. The server checks the role again on the form.

## Layout

- **Section tabs**: Points, Routes, Schedules, Samples (current), Isolates, Excursions, Trend alerts and Investigations.
- **Header**: title "Monitoring samples", an introduction ("Each sample taken at a monitoring point: logged when taken, its readings recorded when available, then reviewed by a reviewer who did none of its work.") and the **New sample** button.
- **Filter**: Search, Status, Excursion.
- **Table** columns: Sample (MS-n link), Point (code link with the area beneath, sortable), Taken (sortable), Occupancy, Taken by, Excursion, State. Occupancy and Taken by give way first on narrow screens. **Columns** chooses which columns show.
- **Empty states**: "No records yet" ("An analyst logs each sample taken at a point with approved limits.") with **New sample** for analysts; "Nothing matches these filters" when a filter excludes everything.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New sample** | Analyst role | Analyst | Opens the New sample form |
| Sample number | Each row | Any reader | Opens the sample |
| Point code | Each row | Any reader | Opens the point |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, max 100 | No | Matches the point code and area, and the sample number (MS-12 or 12) |
| Status | `Sample.state` | All, Awaiting readings, Awaiting review, Awaiting my review, Reviewed | No | Keeps one state. Awaiting my review: samples awaiting review that you did not take, log, record readings for, or record or correct any reading of; reviewer role only, others see no rows |
| Excursion | — | All, Beyond the action limit, Beyond the alert level | No | Keeps samples with a current reading beyond the action limit, or beyond the alert level and none beyond the action limit |
| Point (address only) | `Sample.point` | Point number | No | `?point=` keeps one point's samples; there is no control for it |
| Sample | `Sample.pk` | MS-n | — | Identifier |
| Point | `Sample.point` | Code, with the area beneath | — | Where it was taken |
| Taken | `Sample.taken_at` | Date and time | — | When it was taken |
| Occupancy | `Sample.occupancy` | At rest, In operation, Not applicable | — | State of the area when taken |
| Taken by | `Sample.taken_by` | Person | — | The analyst who took it |
| Excursion | — | "Beyond the action limit" (red), "Beyond the alert level" (amber) or empty | — | The worst current reading |
| State | `Sample.state` | Awaiting readings, Awaiting review, Reviewed | — | Where the sample stands |

## Rules and hidden logic

- **Order and paging**: newest taken first by default; sort by Point or Taken. Paged on the server.
- **Filters**: held in the address. An unknown filter value gives no filter.
- **Permissions**: reading is open to the five roles above. Admin status alone gives no action.
- **Awaiting my review** (Status `mine`) keeps the samples awaiting review that you may review: you did not take, log, record readings for, or record or correct any reading of them. Only holders of the reviewer role get rows; anyone else sees none. The reviewer dashboard counts the same rows.

## Related pages

- New sample
- Monitoring sample record (each row)
- [Monitoring points](/monitoring/)
- [Excursions](/monitoring/excursions/)
