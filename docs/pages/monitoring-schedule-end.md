---
title: End sampling schedule
urls: monitoring:schedule_end
views: monitoring.plan_views.schedule_end
templates: catalog/form.html
models: monitoring.Schedule, core.AuditEvent
reviewed: 2026-12-01
summary: End a sampling schedule so no sample is due under it any more. Quality only. It cannot be undone; add a new schedule to sample the point again. Missed samples before the end still need their reason.
---

## Common tasks

### End a schedule

1. Check the [[Schedule]], [[Samples]] and [[Frequency]] shown.
2. Enter the [[Reason]] and select [[End schedule]]. You return to the schedule.

### Keep the schedule

1. Select [[Cancel]]. Nothing changes.

## Good to know

- Ending cannot be undone. To sample the point again, add a new schedule from the point's page.
- The period under way when you end the schedule is neither due nor missed.
- Missed samples from before the end still wait for someone to record why, and stay listed until then.
- Retiring the point ends its schedules for you, with the reason "The point was retired: ...".

## Purpose

Ends a sampling schedule.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- A schedule that has already ended gives "SCH-n has already ended." and returns to the schedule.

## Layout

- **Header**: title "End schedule · SCH-n", breadcrumbs (Monitoring, Schedules, SCH-n, End schedule) and an introduction: "From now on no sample is due under this schedule, and the period under way is neither due nor missed. Missed samples before it still need their reason. Ending cannot be undone: add a new schedule to sample the point again."
- **Record** panel: Schedule, Samples, Frequency.
- **Form**: Reason, with a hidden expected revision. Buttons **Cancel** (to the schedule) and **End schedule** (red).
- The form opens as a small dialog.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **End schedule** | Schedule in use | Quality | Ends it; message "SCH-n ended."; returns to the schedule |
| **Cancel** | Always | Quality | Returns to the schedule |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | `Schedule.end_reason` | Text, max 2000 | Yes | Why the schedule ends; shown on the schedule and stored in the audit event |
| Expected revision (hidden) | `Schedule.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Checks on saving** (under lock): you hold the quality role; "A reason is required."; the schedule has not ended; the revision is unchanged ("Record changed. Reload before saving.").
- **Effect**: the end time, person and reason are stored, the revision rises by 1 and audit event `monitoring_schedule.ended` records the before and after with your reason.
- **After ending**: only the periods that ended by the day it ended count. The schedule shows "Ended" unless a missed sample still has no reason.
- **Database guards**: after the end, the schedule never changes again and is never deleted.

## Related pages

- Sampling schedule record
- [Sampling schedules](/monitoring/schedules/)
