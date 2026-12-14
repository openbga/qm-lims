---
title: Sampling schedule record
urls: monitoring:schedule_detail
views: monitoring.plan_views.schedule_detail
templates: ops/record.html
models: monitoring.Schedule, monitoring.Missed, monitoring.Point, monitoring.Sample, core.AuditEvent
reviewed: 2026-12-14
summary: One sampling schedule: its frequency and basis, the sample awaited next and each period with the sample that met it, or the reason it was missed. Analysts log samples; quality ends the schedule.
---

## Common tasks

### Log the sample that is due

1. Select [[Log sample]]. It shows to analysts while the schedule is in use and the point has limits in force.
2. Fill in the form that opens with the point and the schedule's occupancy already chosen.

### Record why a sample was missed

1. Read [[Missed, no reason recorded]] for periods that ended with no sample.
2. Select [[Record why missed]], or [[Record why]] on a period. Analysts and quality can do this.

### End the schedule

1. Open the [[More]] menu and select [[End schedule]]. It shows to quality while the schedule is in use.

## Good to know

- A period is met by any sample of the point, in the schedule's state, taken on a day of the period. It does not need to be logged from this page.
- A reason for a missed sample does not meet the period. A sample logged later still counts.
- A schedule is never changed. A new frequency is a new schedule, added after this one ends.
- The page lists the latest 25 periods. Missed periods without a reason are always listed in their own table.

## Purpose

Shows one sampling schedule with how each of its periods stands, and leads to its actions.

## Who can use it

- Sign-in required. Viewing: analyst, reviewer, quality, admin or auditor; others receive 403.
- **Log sample** shows to the analyst role; **End schedule** to quality; **Record why missed** and the **Record why** links to analyst and quality. The server checks the role again on each page. Admin status alone gives no action.

## Layout

- **Header**: title "Sampling schedule SCH-n · CODE", the state, "Revision N" and the action buttons.
- **Notice**: "Missed samples" ("N periods ended with no sample and no reason recorded, the first PERIOD."); or, for an ended schedule, "Ended" ("Ended TIME: <reason>. No sample is due."); or "Sample due" ("One sample due by DATE."). Nothing when the schedule is in use and not due.
- **Details**: Point (link, with its name), Area, Samples, Frequency, First day, Next sample, Basis of the frequency, Added by, Added; and, once ended, Ended, Ended by, Why it ended.
- **Missed, no reason recorded** (when there are some): Period, State, Sample or reason, with a **Record why** link for analyst and quality.
- **Periods**: Period, State, Sample or reason; newest first, the next period to come on top, the latest 25 with a note. Empty: "No period has started yet."
- **Signatures** and **History**: the audit events of the schedule and of its missed-sample records.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record why missed** | A missed period has no reason | Analyst, quality | Opens the Record why missed form |
| **Log sample** | Schedule in use; point not retired; limits in force | Analyst | Opens the New sample form with the point and occupancy chosen |
| **End schedule** (under More) | Schedule in use | Quality | Opens the End schedule form |
| **Record why** (on a period) | The period is missed without a reason | Analyst, quality | Opens the form with that period ticked |
| Point, sample links | Where shown | Any reader | Open the point or the sample |

The header shows one primary action: **Log sample** while a sample is due, otherwise **Record why missed**.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Samples | `Schedule.occupancy` | At rest, In operation, Not applicable | — | The state the samples are taken in |
| Frequency | `every`, `unit`, `weekdays` | Text | — | For example "Every week" or "Every day (Mon, Fri)" |
| First day | `Schedule.starts_on` | Date | — | The first day of the first period |
| Next sample | — | Period and note | — | The period under way with "Due until DATE", or the next one to come with "Upcoming"; empty once ended |
| Basis of the frequency | `Schedule.basis` | Text | — | Where the frequency comes from |
| Added by, Added | `created_by`, `created_at` | Person, date and time | — | Who added it and when |
| Ended, Ended by, Why it ended | `ended_at`, `ended_by`, `end_reason` | Date and time, person, text | — | Shown once ended |
| Revision | `Schedule.revision` | Integer | — | 1 while in use, 2 once ended |
| Period | — | Date, or "first to last day" | — | One period of the schedule |
| State | — | Upcoming, Due, Sampled, Missed, Missed, reason recorded | — | How the period stands today |
| Sample or reason | `Sample`, `Missed.reason` | MS-n link, or the reason with the quality-system reference beneath; who recorded it and when are in the history | — | The sample that met the period, or why none was taken |

## Rules and hidden logic

- The first day, period dates and notices use the laboratory’s date format. A range includes its last day. The period choices on **Record why missed** keep YYYY-MM-DD.
- **State shown**: "N samples missed" (red) first; then Ended; then Due (amber); then Sampled (green: the period under way has its sample); otherwise Upcoming.
- **Periods**: worked out each time from the first day, the frequency, the samples logged and the missed-sample records; nothing is stored. Periods follow each other from the first day. A schedule in days skips a period that would start on a weekday it does not sample.
- **A period** is Upcoming before its first day, Due from its first day until a sample meets it, Sampled once one does, Missed once it ended with none, and "Missed, reason recorded" once someone records why. A sample logged later for an explained period turns it to Sampled.
- **Ended schedule**: only the periods that ended by the end day count, so the period under way is neither due nor missed.
- **Log sample** needs approved limits in force at the point; the server checks again on the sample form.
- **Permissions**: admin status alone gives no action.

## Related pages

- [Sampling schedules](/monitoring/schedules/)
- Monitoring point record
- New sample, Record why missed, End schedule
- Monitoring sample record (each sampled period)
