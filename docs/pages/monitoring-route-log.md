---
title: Log route samples
urls: monitoring:route_log
views: monitoring.plan_views.route_log
templates: catalog/form.html
models: monitoring.Sample, monitoring.Route, monitoring.Stop, monitoring.Schedule, core.AuditEvent
reviewed: 2026-12-01
summary: Log the samples taken on a sampling route in one go: tick each point sampled, with the time, the sampler and the state of the area. Analyst only. If any point is refused, none is logged.
---

## Common tasks

### Log the samples of a round

1. Check [[Taken]], [[Taken by]] and [[Occupancy]]. Add a [[Note]] if a reviewer needs one.
2. Tick [[Sampled]] for each point sampled. Points with a sample due in the chosen state are ticked for you.
3. Select [[Log samples]]. The route opens and the message names the samples.

### Give one point its own time

1. Enter the time in [[Its own time]] under that point and tick [[Sampled]]. Leave it empty to use the time above.

### Leave without logging

1. Select [[Cancel]]. Nothing is logged.

## Good to know

- Each point becomes its own sample, judged by that point's limits in force when it was taken. The route itself is not recorded on the sample.
- All or none: if one point is refused, no sample is logged, and the page names each refused point with the reason.
- Points that are retired or have no approved limits are not listed, and the page says how many.
- Changing [[Occupancy]] on the form does not change which points are ticked. Tick them yourself.

## Purpose

Logs the samples taken on a sampling route.

## Who can use it

- Sign-in required. **analyst** role only; others, including admin alone, receive 403.
- A retired route gives "CODE is retired." and returns to the route. A route with no point that takes a sample now gives "No point of CODE takes a sample now." and returns to the route.

## Layout

- **Header**: title "Log samples · CODE", breadcrumbs (Monitoring, Routes, CODE, Log samples) and an introduction: "Tick each point sampled, in the route's order; the points with a sample due in the chosen state are ticked for you. Each is logged as its own sample, judged by its point's limits in force when it was taken. If any is refused, none is logged." When some points are left out it adds "N point(s) of the route, retired or without approved limits, cannot be sampled and is not listed."
- **Form section** Samples: Taken, Taken by, Occupancy, Note. Then one section for each point, titled "N. CODE · name" in the route's order, with Sampled (the note beneath says what is due there) and Its own time. A note says what you record is kept in the audit trail under your name. Buttons **Cancel** (to the route) and **Log samples**.
- The form opens as a large dialog.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Log samples** | Always | Analyst | Logs a sample for each ticked point; message "N samples logged on CODE: MS-1, MS-2."; returns to the route |
| **Cancel** | Always | Analyst | Returns to the route |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Taken (time zone) | `Sample.taken_at` | Date and time | Yes | When the samples were taken. Starts at the current time |
| Taken by | `Sample.taken_by` | Choice of active analysts | Yes | The analyst who took the samples. Starts as you |
| Occupancy | `Sample.occupancy` | At rest, In operation, Not applicable | Yes | The state of the area. Starts as the address `?occupancy=` when valid, otherwise the state with most points due, otherwise Not applicable for a water, gas or steam first point and In operation for any other |
| Note | `Sample.note` | Text | No | Logged with each sample |
| Sampled (one for each point) | — | Tick box | — | Whether the point was sampled. The note beneath names each schedule in use, for example "in operation: due until DATE", "at rest: next from DATE" or "N missed", or "No schedule in use." |
| Its own time (time zone) | `Sample.taken_at` | Date and time | No | A time for this point where it differs; empty uses Taken |

## Rules and hidden logic

- **Ticked at first**: points with a schedule in use that is due in the chosen state; when none is due in that state, every point.
- **Checks on the form**: the points listed are still the route's points that take a sample, in the same order ("The route's points, or which of them take a sample, changed. Reload the page."), so a point changed meanwhile is never dropped silently; at least one point is ticked ("Tick the points sampled."); a point with its own time is ticked ("Tick it, or clear its time.").
- **Checks on saving** (under lock): the route is not retired ("CODE is retired."); the ticked points are still on the route ("The route's points changed. Reload the page."). Each sample then meets the checks of the New sample page: not retired, not more than five minutes in the future, an active analyst, limits in force at that time, a parameter that applies to the occupancy.
- **All or none**: refusals are listed as "POINT: reason" and nothing is logged.
- **Effect**: for each ticked point, in the route's order, a sample awaiting readings at revision 1 with the limits version in force at its time frozen on it, and audit event `monitoring_sample.logged`. A sample taken in a schedule's state on a day of a period meets that period.
- **Independence**: whoever took or logged a sample cannot review it.

## Related pages

- Sampling route record
- [Monitoring samples](/monitoring/samples/)
- New monitoring sample
