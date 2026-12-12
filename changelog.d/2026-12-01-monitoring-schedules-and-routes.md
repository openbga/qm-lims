---
date: 2026-12-01
type: added
impact: high
pr: 87
title: Monitoring schedules with missed samples, and sampling routes
area: Monitoring
link: monitoring:schedule_list
---
Quality gives a monitoring point a schedule: one sample due every so many days, weeks or months, at rest, in operation or for a utility. The samples due are listed in **Reminders**, and a period that ends with no sample stays listed until an analyst or quality person records why it was missed. Under **Routes**, quality lists the points sampled together in the order they are sampled. An analyst logs a route's samples in one go with **Log samples**, and the points due are already ticked.

## Technical notes

- Migrations `monitoring.0003_schedules_routes` (tables for schedules, missed samples, routes and their points) and `monitoring.0004_schedule_route_guards` (database triggers: nothing is deleted, a schedule changes only when it ends, a missed sample never changes, a retired route's points never change). Run `migrate`; no setting.
- New pages under `/monitoring/schedules/` and `/monitoring/routes/`, and **New schedule** on a point. Retiring a point now also ends its schedules in use. **New sample** accepts `?occupancy=` to preselect the state.
- No period is stored: periods are worked out from each schedule's first day, the samples logged and the missed samples recorded, in the deployment's time zone.
- Audit actions: `monitoring_schedule.created`, `monitoring_schedule.ended`, `monitoring_missed_sample.recorded`, `monitoring_route.created`, `monitoring_route.point_added`, `monitoring_route.point_removed`, `monitoring_route.reordered`, `monitoring_route.retired`.
- The reminders gain the kind `sampling` (**Monitoring samples**).
