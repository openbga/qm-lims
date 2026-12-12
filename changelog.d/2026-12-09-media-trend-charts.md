---
date: 2026-12-09
type: added
impact: high
title: Follow the performance of culture media on trend charts
area: Trends
link: trending:chart_list
pr: 129
---
Under **Trends**, quality can now select **New trend chart of media performance** to follow one test organism on a culture medium: the productivity ratio against the reference medium, or the recovery of a counted check as a percentage of the expected count, from every growth-promotion check of the medium's lots in the order the media were read. Limits are drafted and approved as on other trend charts, computed from at least 10 results or entered. A result that breaks a rule raises an out-of-trend alert on the chart, in **Reminders**, and on the medium lot's page and its release page, where it never blocks the release. Quality evaluates it like any other out-of-trend alert.

## Technical notes
- Trending migration 0005 adds the chart kind `media` (no material or stage; `medium`, `organism` and `strain`, unique case-insensitively with the quantity `productivity` or `recovery`). `Chart.material` becomes nullable, `Chart.unit` may be empty for a productivity ratio, and `EvaluationAlert` can name a growth-promotion check and the result's place (`growth_check`, `position`) instead of a test. The alert insert guard is replaced to check those alerts. The new columns have database defaults, so the previous release keeps working while the deployment migrates. Reversing the migration fails once a chart of media performance or its alert exists.
- Approval of media limits freezes `oq.trend-limits/1` with the chart's medium, organism and strain. Its computed baseline lists each check, place, lot, day read and time recorded. An evaluation's `oq.out-of-trend/1` content gives a media alert's check, place, lot, day read and finding.
- Audit actions are those of other trend charts. `trend_chart.created` names the check result the chart was created from.
