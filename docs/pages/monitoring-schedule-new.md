---
title: New sampling schedule
urls: monitoring:schedule_new
views: monitoring.plan_views.schedule_new
templates: catalog/form.html
models: monitoring.Schedule, monitoring.Point, monitoring.Limits, core.AuditEvent
reviewed: 2026-12-01
summary: Add a sampling schedule to a monitoring point: one sample due in each period, from a first day, in one state of the area. Quality only. A schedule is never changed; end it and add another.
---

## Common tasks

### Add a schedule

1. Choose the [[Occupancy]] the samples are taken in.
2. Set [[Every]] and [[Unit]], tick the [[Days sampled]] for a schedule in days, and check the [[First day]].
3. Enter the [[Basis of the frequency]] and the [[Reason]], then select [[Create schedule]]. The schedule opens.

### Leave without adding

1. Select [[Cancel]]. Nothing is added.

## Good to know

- Open this form from the point's page: [[More]], then [[New schedule]]. The point needs approved limits in force; without them the form does not open and says so.
- A point has one schedule in use for each occupancy. To change a frequency, end the schedule and add another.
- The first day is today or later. A period is due from its first day until a sample in the chosen state meets it.
- [[Days sampled]] counts only for a schedule in days, which needs at least one day ticked, and a first period that starts on one of them.

## Purpose

Adds a sampling schedule to a monitoring point.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- A retired point is refused: "CODE is retired: it takes no new schedule." and you return to the point.

## Layout

- **Header**: title "New schedule · CODE", breadcrumbs (Monitoring, the point, New schedule) and an introduction: "One sample of the point is due in each period, from the first day on. A sample logged in the schedule's state on any day of a period meets it. A schedule is never changed: to change a frequency, end the schedule and add another."
- **Record** panel: Point, Area.
- **Form sections**: Samples (Occupancy), Frequency (Every, Unit, Days sampled, First day, Basis of the frequency) and Change control (Reason). Buttons **Cancel** (to the point) and **Create schedule**.
- The form opens as a large dialog.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Create schedule** | Always | Quality | Creates the schedule; message "SCH-n created: every 2 weeks." (the frequency); opens the schedule |
| **Cancel** | Always | Quality | Returns to the point |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Occupancy | `Schedule.occupancy` | At rest, In operation, Not applicable | Yes | The state of the area the samples are taken in; a sample logged in another state does not count. Starts as Not applicable for water, compressed gas and clean steam points, otherwise In operation |
| Every | `Schedule.every` | Whole number, 1 to 366 | Yes | With Unit: every 1 day, every 2 weeks, every 3 months. Starts at 1 |
| Unit | `Schedule.unit` | Days, Weeks, Months | Yes | Starts at Weeks |
| Days sampled | `Schedule.weekdays` | Monday to Sunday, tick any | No | For a schedule in days: the days of the week a period starts on; a period that would start on another day is not due. Ignored for weeks and months. All ticked at first |
| First day | `Schedule.starts_on` | Date | Yes | The first day of the first period: today or later. Starts as today |
| Basis of the frequency | `Schedule.basis` | Text, max 4000 | Yes | Where the frequency comes from: the sampling plan, procedure or risk assessment, with its reference |
| Reason | audit event | Text, max 2000 | Yes | Why the schedule is added; stored in the audit event |

## Rules and hidden logic

- **Checks on saving** (under the point's lock): you hold the quality role; "A reason is required."; the point is not retired ("CODE is retired: it takes no new schedule."); approved limits are in force ("CODE has no approved limits in force."); at least one parameter of those limits applies to the occupancy chosen ("No parameter of <limits version> applies to a sample <state>."); no schedule is in use for that point and occupancy ("CODE has a schedule in use for samples <state>: end it first.").
- **Frequency**: Every runs from 1 to 366 days, 52 weeks or 24 months, otherwise "Enter a whole number from 1 to N <unit>." The first day must not be before today: "A schedule starts today or later."
- **Days sampled** (schedules in days): at least one day ticked ("Choose at least one day of the week."), and among the first seven periods one must start on a ticked day, otherwise nothing would ever be due ("No period of this schedule starts on a day it samples."), as with every 7 days from a Monday with only Tuesday ticked.
- **Months**: a period starting on the 31st ends on the last day of a shorter month and starts again on the 31st where there is one.
- **Effect**: the schedule is created in use at revision 1 and audit event `monitoring_schedule.created` records it with your reason.
- **Database guards**: a schedule is never deleted and changes only once, when it ends. Only one schedule in use is allowed for a point and occupancy.

## Related pages

- Monitoring point record
- Sampling schedule record (opens after saving)
- [Sampling schedules](/monitoring/schedules/)
