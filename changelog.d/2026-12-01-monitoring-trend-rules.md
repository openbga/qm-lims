---
date: 2026-12-01
type: added
impact: high
title: Trend rules for monitoring results, with trend alerts investigated like excursions
area: Monitoring
link: monitoring:trend_list
pr: 88
---
Quality can now give a draft of a monitoring point's limits trend rules: a number of samples in a row with an excursion, a number of excursions, or of excursions beyond the action limit, within a number of days, and results in a row each nearer the limit. Another quality person approves the rules with the levels. A reading that completes one raises a trend alert. Alerts show on the point, the sample, the new **Trend alerts** list and in **Reminders** until quality covers them in an investigation, alone or with excursions. The investigation outcome now reads **Confirmed** or **Not confirmed**.

## Technical notes

- Migrations `monitoring.0005_trend_rules` (trend rule settings on limits versions and a table of covered trend alerts) and `monitoring.0006_trend_guards` (database triggers: a covered trend alert is added only while its investigation is open and never changes, and a reading covered as a trend alert is not corrected). Run `migrate`; no setting. Existing versions keep no trend rule.
- New pages `/monitoring/limits/<id>/trend-rules/` (**Set trend rules** on a draft) and `/monitoring/trend-alerts/`. Investigation forms take trend alerts beside excursions.
- Alerts are worked out from the current readings whenever they are read; only those an investigation covers are stored, with what each rule found.
- Frozen content schemas move to `oq.monitoring-limits/2` (adds `trend`) and `oq.excursion-investigation/2` (adds `trend_alerts`). Content signed before keeps version 1.
- Audit action `monitoring_limits.trend_rules_set`; the `opened` and `excursions_added` events of an investigation list `trend_alerts`.
- The reminders gain the kind `monitoring_trend` (**Monitoring trend alerts**).
