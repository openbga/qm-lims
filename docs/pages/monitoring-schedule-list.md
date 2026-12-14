---
title: Sampling schedules
urls: monitoring:schedule_list
views: monitoring.plan_views.schedule_list
templates: ops/list.html
models: monitoring.Schedule, monitoring.Missed, monitoring.Point, monitoring.Route
reviewed: 2026-12-14
summary: How often each monitoring point is sampled, with the next sample awaited and any missed sample still without a reason. Find schedules that are due or missed and open one. Quality adds schedules from the point.
---

## Common tasks

### Find schedules that need a sample

1. Choose [[Due now]] in [[Status]] and apply the filter.
2. Select the schedule number to open it, then select [[Log sample]].

### Find missed samples without a reason

1. Choose [[Missed, no reason recorded]] in [[Status]] and apply the filter.
2. Open the schedule and select [[Record why missed]]. Analysts and quality can do this.

### Find the schedules of a route or point

1. Choose a route in [[Route]], or type a point code or area in [[Search]], and apply the filter.
2. Select the point code to open the point.

## Good to know

- There is no New button here. Quality adds a schedule from the point's page, under [[More]].
- A missed sample stays in the State column until someone records why, even after its schedule has ended.
- [[Route]] lists only routes in use, and keeps the schedules of every point on the chosen route.
- A schedule is never changed. To change a frequency, quality ends the schedule and adds another.

## Purpose

The register of sampling schedules. A schedule makes one sample of a point due in each period (every so many days, weeks or months). A period that ends with no sample is missed until someone records why.

## Who can use it

- Sign-in required. Roles that can open it: analyst, reviewer, quality, admin and auditor. Others receive 403.
- The page changes nothing and has no action buttons.

## Layout

- **Section tabs**: Points, Routes, Schedules (current), Samples, Isolates, Excursions, Trend alerts and Investigations.
- **Header**: title "Sampling schedules" and an introduction ("How often each point is sampled: one sample due in each period. A period that ends with no sample is missed until someone records why.").
- **Filter**: Search, Status, Route.
- **Table** columns: Schedule (SCH-n link), Point (code link with the area beneath, sortable), Samples (the occupancy; gives way first on narrow screens), Frequency, Next sample, State. **Columns** chooses which columns show.
- **Empty states**: "No records yet" ("Quality adds a schedule to a point from the point's page.") and "Nothing matches these filters" when a filter excludes everything.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Schedule number | Each row | Any reader | Opens the schedule |
| Point code | Each row | Any reader | Opens the point |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, max 100 | No | Matches the point code or area (contains, any case) and the schedule number (SCH-12 or 12) |
| Status | — | All; Due now; Missed, no reason recorded; In use; Ended | No | Keeps schedules with a sample due now, with a missed sample without a reason, in use, or ended |
| Route | — | All, or a route in use | No | Keeps the schedules of the points on that route |
| Schedule | `Schedule.id` | SCH-n | — | Identifier |
| Point | `Point.code`, `area` | Code, area beneath | — | The point sampled |
| Samples | `Schedule.occupancy` | At rest, In operation, Not applicable | — | The state the samples are taken in; a sample in another state does not count |
| Frequency | `every`, `unit`, `weekdays` | Text | — | For example "Every 2 weeks", or "Every day (Mon, Wed)" when only some weekdays count |
| Next sample | — | Period and note | — | The period awaited next: "Due until DATE" when due now, otherwise "Upcoming"; empty for an ended schedule |
| State | — | Status label | — | "N samples missed" (red), "Ended", "Due" (amber), "Sampled" (green) or "Upcoming" |

## Rules and hidden logic

- **Next sample** and its due date use the laboratory’s date format. A one-day period shows one date. A longer period includes both days shown.
- **State shown**: missed samples without a reason first; then Ended; then Due (the period under way has no sample yet); then Sampled (the period under way has one); otherwise Upcoming.
- **Periods**: worked out from the first day, the frequency and the samples logged; nothing is stored. Days are the installation's local days. Any sample of the point in the schedule's state taken on a day of the period meets it.
- **Due now** and **Missed, no reason recorded** are worked out for every schedule before paging. The quality dashboard counts the rows of **Missed, no reason recorded** and dates the oldest from the first day of its earliest missed period.
- **Order and paging**: by point code, then occupancy by default; sort by Point. Paged on the server.
- **Filters**: held in the address, so a filtered list can be bookmarked. The address also accepts `point=` with a point number to list one point's schedules. An unknown filter value gives no filter.
- **Permissions**: reading is open to the five roles above. Admin status alone gives no action.

## Related pages

- [Monitoring points](/monitoring/)
- [Sampling routes](/monitoring/routes/)
- [Monitoring samples](/monitoring/samples/)
- Sampling schedule record (each row)
- [Reminders](/planning/reminders/)
