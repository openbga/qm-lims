---
title: Monitoring point record
urls: monitoring:point_detail
views: monitoring.views.point_detail
templates: ops/record.html
models: monitoring.Point, monitoring.Limits, monitoring.LimitLine, monitoring.Sample, monitoring.Reading, monitoring.Schedule, monitoring.Missed, core.AuditEvent
reviewed: 2026-12-14
summary: One monitoring point: its place, limits and trend rules in force, excursions and trend alerts not investigated, sampling schedules, latest samples and limits versions. Analysts log samples; quality drafts limits and investigates.
---

## Common tasks

### Log a sample here

1. Select [[Log sample]]. It shows to analysts while the point has limits in force.
2. Fill in the form that opens with this point already chosen.

### Draft new limits

1. Select [[Draft limits]]. It shows to quality while the point has no draft; with a draft it reads [[Open draft]].
2. Another quality person approves the draft on its own page.

### Investigate excursions and trend alerts

1. Read [[Excursions not investigated]] and [[Trend alerts not investigated]] for readings beyond a level or limit, or that broke a trend rule, with no investigation.
2. Select [[Investigate excursions]], or [[Investigate trend alerts]] when only alerts wait. It shows to quality and opens an investigation with this point's items ticked.

### Add a sampling schedule

1. Open the [[More]] menu and select [[New schedule]]. It shows to quality while the point has limits in force.
2. Read [[Sampling schedules]] for what is due and any missed sample still without a reason.

### Retire the point

1. Open the [[More]] menu and select [[Retire point]]. It shows to quality while the point is not retired.

## Good to know

- A retired point shows no actions. Its samples keep their readings and reviews, and their excursions are still investigated.
- The point's classification and levels are not stored on the point: they come from the version of its limits in force.
- A trend alert is a reading that completed the pattern of a trend rule of its sample's limits version. It is worked out from the readings and can change until an investigation covers it.
- A sample is judged by the version in force when it was taken, not by the version in force when you open this page.
- Retiring the point ends its schedules in use. Ended schedules are hidden here unless a missed sample still waits for its reason.

## Purpose

Shows one monitoring point with everything that defines and follows it, and leads to its actions.

## Who can use it

- Sign-in required. Viewing: analyst, reviewer, quality, admin or auditor; others receive 403.
- **Log sample** shows to the analyst role; **Investigate excursions**, **Open draft**, **Draft limits**, **New schedule** and **Retire point** show to the quality role. The server checks the role again on each page. A retired point shows none of them.

## Layout

- **Header**: "Monitoring point CODE", the state (Retired, "N excursions not investigated", "N trend alerts not investigated", "No approved limits" or "In use"), the code, "Revision N" and the action buttons.
- **Notice**: for a retired point "Retired <time>: <reason>. No new sample is logged here."; for a point with open excursions "Excursions not investigated" ("N readings beyond a level or limit with no investigation yet.", with ", and N trend alerts not investigated." in place of the full stop when it also has open alerts); for a point with only open trend alerts, "Trend alerts not investigated" (amber; "N readings broke a trend rule of its limits version with no investigation yet."); for a point with scheduled samples missed and no reason recorded (and no excursions) "Missed samples" ("N scheduled samples missed with no reason recorded yet: see its schedules."); for a point with no limits in force "No approved limits" ("Samples are logged once a version of its limits is approved.").
- **Details**: Name, Area, Kind, Classification, Limits in force (link to the version) and Trend rules (each rule in words, or "None"), all from the version in force, Description, Created by, Created.
- **Limits in force · vN** (when a version is in force): Parameter (with its code), Applies to samples, Unit, Result type, Limits are, Alert level, Action limit.
- **Excursions not investigated** (when there are some): Sample, Parameter, Reading, Limits, Taken, Excursion.
- **Trend alerts not investigated** (when there are some): Sample, Parameter, Reading, Taken, Rules broken, Samples counted.
- **Sampling schedules** (when the point has any schedule): Schedule (SCH-n link), Samples, Frequency, Next sample, State. Schedules in use first, then ended ones that still have a missed sample without a reason; a note says how many other ended schedules are not shown. Empty (every schedule ended, none with a missed sample waiting): "No schedule in use."
- **Latest samples**: Sample, Taken, Taken by, State; the latest 25, with a note that the Samples list shows them all. Empty: "No sample yet."
- **Versions**: Version, Classification, Approved, Superseded, State (Draft, In force, Superseded). Empty: "No version yet."
- **Signatures** and **History**: the audit events of the point.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Log sample** | Not retired; limits in force | Analyst | Opens the New sample form for this point |
| **Investigate excursions** | Not retired; excursions not investigated | Quality | Opens the New investigation form with this point's excursions and trend alerts ticked |
| **Investigate trend alerts** | Not retired; trend alerts but no excursion not investigated | Quality | Opens the New investigation form with this point's trend alerts ticked |
| **Open draft** | Not retired; the point has a draft | Quality | Opens the draft |
| **Draft limits** | Not retired; no draft | Quality | Opens the Draft limits form |
| **New schedule** (under More) | Not retired; limits in force | Quality | Opens the New schedule form |
| **Retire point** (under More) | Not retired | Quality | Opens the Retire point form |
| Schedule number | Each schedule row | Any reader | Opens the schedule |
| Limits and version links | Where shown | Any reader | Open that limits version or sample |

The header shows one primary action: Investigate excursions (or Investigate trend alerts) for quality when the point has any waiting, otherwise Log sample for an analyst, otherwise Draft limits for quality when no limits are in force.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Name, Area, Kind | `Point.name`, `area`, `kind` | Text, label | — | What and where |
| Classification | `Limits.classification` | Text | — | Grade, class or zone from the version in force |
| Limits in force | `Limits.version` | v1, v2 ... | — | Link to the approved version in force now |
| Trend rules | `Limits.trend_rules` and their numbers | Words | — | The rules of the version in force; "None" when it has none; empty when no version is in force |
| Description | `Point.description` | Text | — | Where exactly the point is and how it is sampled |
| Created by, Created | `created_by`, `created_at` | Person, date and time | — | Who created it and when |
| Revision | `Point.revision` | Integer | — | Rises with each change |
| Latest samples | `Sample` | MS-n, time, person, state | — | Awaiting readings, Awaiting review or Reviewed |
| Versions | `Limits` | v1 ..., dates, state | — | Every version of the point's limits |

## Rules and hidden logic

- Dates in **Sampling schedules** use the laboratory’s date format. The next period runs through the last day shown, just as it does on the linked schedule.
- **Notice order**: Retired; then excursions not investigated; then trend alerts not investigated; then missed scheduled samples; then no approved limits. The missed count adds up the periods of the point's schedules that ended with no sample and no reason.
- **State shown**: Retired; then excursions not investigated; then "N trend alerts not investigated" (amber); then "No approved limits" when no version is in force now; otherwise "In use".
- **Limits in force**: the approved version approved by now and not superseded. A draft is not in force.
- **Excursions**: current readings beyond an alert level or an action limit that no investigation covers, newest sample first. A corrected reading drops out and its correction takes its place.
- **Trend alerts**: readings of this point that completed the pattern of a trend rule of their sample's limits version and that no investigation covers, oldest first.
- **Permissions**: admin status alone gives no action.

## Related pages

- [Monitoring points](/monitoring/)
- Limits record, New sample, New investigation, Draft limits, New schedule, Retire point
- [Sampling schedules](/monitoring/schedules/) and Sampling schedule record (each schedule row)
- Monitoring sample record (each sample row)
- [Trend alerts](/monitoring/trend-alerts/)
