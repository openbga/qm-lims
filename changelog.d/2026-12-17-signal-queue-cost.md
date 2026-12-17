---
date: 2026-12-17
type: changed
impact: medium
title: Unassigned signals and the trend chart list stay fast as results accumulate
area: Dashboard
link: trending:chart_list
---
The quality dashboard's **Unassigned signals** and the lists they open (**Trend charts** with open alerts, **Trend alerts**, **Sampling schedules** with missed samples) now read the same number of database statements however many reviewed results, monitoring readings and schedule periods are kept. A chart with 10,000 reviewed results opens in about a quarter of the time it took before. The counts and the rows listed are unchanged.

## Technical notes

- `trending.series.reviewed_tests` matches each lot's current assignment once per chart instead of twice per test, and returns a list; `all_series(light=True)` reads only the fields that judging a release result needs. The chart list reuses the series it read to filter **Open alerts**.
- The missed-schedules filter and the schedule, missed-sample and trend-alert reads pass their identifiers as one PostgreSQL array parameter (`monitoring.schedules.any_of`) instead of one `CASE WHEN` clause or `IN` placeholder per row.
- No migration or setting.
