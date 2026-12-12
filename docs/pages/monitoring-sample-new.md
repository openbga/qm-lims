---
title: New monitoring sample
urls: monitoring:sample_new
views: monitoring.views.sample_new
templates: catalog/form.html
models: monitoring.Sample, monitoring.Point, monitoring.Limits, core.AuditEvent
reviewed: 2026-12-01
summary: Log a sample taken at a monitoring point. Analyst only. The limits in force when it was taken judge it; its readings are recorded afterwards, for a plate after incubation.
---

## Common tasks

### Log a sample

1. Choose the [[Point]] and enter when the sample was taken in the time field below it.
2. Check [[Taken by]], choose the [[Occupancy]] of the area and add a [[Note]] if a reviewer needs one.
3. Select [[Log sample]]. The sample opens, awaiting readings.

### Leave without logging

1. Select [[Cancel]]. Nothing is logged.

## Good to know

- The point list offers only points that are not retired and have approved limits in force.
- For a settle plate enter when the exposure ended. The limits in force at that moment judge the sample.
- You cannot log a sample taken more than five minutes in the future.
- Logging is not a reading. Record readings on the sample once they are available.

## Purpose

Logs a sample taken at a point.

## Who can use it

- Sign-in required. **analyst** role only; others, including admin alone, receive 403.

## Layout

- **Header**: title "New sample" and an introduction: "Log a sample when it is taken; record its readings when they are available, for a plate after incubation."
- **Form section** Sample: Point, the time field (labelled "Taken" with the time zone of the installation in brackets), Taken by, Occupancy, Note. Buttons **Cancel** (to the point when you came from one, otherwise to the sample list) and **Log sample**. A note says what you record is kept in the audit trail under your name.
- The address `?point=` chooses the point and, for water, compressed gas and clean steam, sets Occupancy to Not applicable; for other kinds it sets In operation. `?occupancy=` with `at_rest`, `in_operation` or `not_applicable` then chooses the Occupancy instead; a sampling schedule's **Log sample** uses it.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Log sample** | Always | Analyst | Logs the sample; message "MS-n logged at CODE."; opens the sample |
| **Cancel** | Always | Analyst | Returns to the point or the list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Point | `Sample.point` | Choice (search) of "code · name · area" | Yes | A point in use with approved limits |
| Taken (time zone) | `taken_at` | Date and time | Yes | When the sample was taken: for a settle plate, when the exposure ended. Starts at the current time |
| Taken by | `taken_by` | Choice of active analysts | Yes | The analyst who took the sample. Starts as you |
| Occupancy | `occupancy` | At rest, In operation, Not applicable | Yes | Whether the area was at rest or in operation; not applicable for water and other utilities |
| Note | `note` | Text | No | The media lot or instrument, the activity under way, the person sampled, or anything unusual |

## Rules and hidden logic

- **Checks on saving** (under the point's lock): the point is not retired ("CODE is retired: it takes no new sample."); the time is not more than five minutes ahead ("A sample is logged once it has been taken."); Taken by is an active analyst ("Choose an active analyst."); a version of the point's limits was in force at that time ("No approved limits of CODE were in force at that time."); and at least one parameter of that version applies to the occupancy chosen ("No parameter of CODE vN applies to a sample at rest.").
- **Effect**: the sample is created awaiting readings at revision 1, with the limits version in force at the time taken frozen on it, and you as the person who logged it. Audit event `monitoring_sample.logged`.
- **Independence**: whoever took or logged a sample cannot review it.

## Related pages

- Monitoring point record
- [Monitoring samples](/monitoring/samples/)
- Monitoring sample record (opens after saving)
