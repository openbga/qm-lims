---
title: Record why a sample was missed
urls: monitoring:missed_record
views: monitoring.plan_views.missed_record
templates: catalog/form.html
models: monitoring.Missed, monitoring.Schedule, core.AuditEvent
reviewed: 2026-12-01
summary: Record why no sample was taken in one or more periods of a schedule that ended without one. Analyst or quality. The reason is kept and never changed.
---

## Common tasks

### Record why samples were missed

1. Tick the periods under [[Missed samples]] that one reason explains.
2. Enter [[Why it was not taken]]. Add a [[Quality-system reference]] if your procedure asks for one.
3. Select [[Record why missed]]. You return to the schedule.

### Leave without recording

1. Select [[Cancel]]. Nothing is recorded.

## Good to know

- The reason is kept and never changed. You cannot edit or delete it afterwards.
- One reason can explain several periods, but each period gets its own record.
- Recording a reason does not cancel the miss. A sample logged later for that period still counts as taken.
- Opening the form from a [[Record why]] link ticks that period for you.

## Purpose

Records why the sample due in a period of a schedule was not taken.

## Who can use it

- Sign-in required. **analyst** or **quality** role; others, including admin alone, receive 403.
- A schedule with no missed sample without a reason gives "SCH-n has no missed sample without a reason." and returns to the schedule.

## Layout

- **Header**: title "Record why missed · SCH-n", breadcrumbs (Monitoring, Schedules, SCH-n, Record why missed) and an introduction: "Record why no sample was taken in a period that ended without one. The reason is kept and never changed; a sample logged later for that period still counts."
- **Record** panel: Point, Samples, Frequency.
- **Form sections**: Missed samples (one tick box for each missed period without a reason) and Reason (Why it was not taken, Quality-system reference). A note says what you record is kept in the audit trail under your name. Buttons **Cancel** (to the schedule) and **Record why missed**.
- The form opens as a medium dialog.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record why missed** | Always | Analyst, quality | Records the reason for each ticked period; message "Reason recorded for N missed sample(s)."; returns to the schedule |
| **Cancel** | Always | Analyst, quality | Returns to the schedule |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Missed samples | `Missed.period_start` | Tick boxes, one per missed period | Yes | The periods this reason explains, at most 100. The address `?period=` with a first day ticks that period |
| Why it was not taken | `Missed.reason` | Text, max 4000 | Yes | For example: no production in the area that day, the room was shut down for maintenance, the sampler failed |
| Quality-system reference | `Missed.quality_reference` | Text, max 200 | No | The deviation recorded for the missed sample, where the laboratory's procedure asks for one |

## Rules and hidden logic

- **Periods offered**: the periods of the schedule that ended with no sample in them and no reason recorded yet, oldest first, labelled as on the schedule.
- **Checks on saving** (under the point's lock, as logging a sample holds it): you hold the analyst or quality role; "A reason is required."; at least one period is chosen ("Choose the missed samples this reason explains."); at most 100 ("Choose at most 100 at a time."); each period is still missed without a reason ("No longer missed without a reason: DATE. Reload the page.").
- **Effect**: one missed-sample record for each period, with the reason, the reference, you and the time. Audit event `monitoring_missed_sample.recorded` for each, with the schedule, point, period, reason and reference.
- **Database guards**: a missed-sample record is never changed or deleted, and a period has at most one.
- Not enforced by this page: whether the reason is adequate, or whether a deviation exists for the reference.

## Related pages

- Sampling schedule record
- [Sampling schedules](/monitoring/schedules/)
