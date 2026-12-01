---
date: 2026-11-30
pr: 80
type: added
impact: high
title: Trend charts of stability results with out-of-trend alerts
area: Trends
link: trending:chart_list
---
From a stability study, quality creates a **Trend chart** of one test at one storage condition for every study of the protocol in that container closure: the reviewed results are drawn by study over months on stability. Another quality person approves its **Rules** with a signature: a result outside the prediction interval of its study's earlier results or of the other studies at the same time point, a change from the study's initial result of at least an amount set, or the study's line outside the acceptance criterion at a shelf life. A result that meets its specification and breaks a rule raises an out-of-trend alert, shown on the chart, the study, the pull and the reminders, and evaluated with a signed conclusion as release alerts are.

## Technical notes

- Migration `trending.0003` adds the chart's kind, protocol code, product, container closure and storage condition, the rule settings of a version (confidence, earlier time points, other studies, change amount and whether it is a percentage, shelf life) and the details kept with an alert; existing charts become charts of release results and keep their uniqueness. Migration `trending.0004` replaces the alert guard so that a stability alert names a test of a pull of the chart's studies with its study, time point and findings. No existing row changes.
- Approval of rules freezes `oq.stability-trend-rules/1`; an evaluation's `oq.out-of-trend/1` content adds, for a stability alert, its study, time point and the figures each rule found. The audit actions are those of release charts (`trend_chart.created`, `trend_limits.drafted`, `trend_limits.changed`).
- The prediction intervals (`stability/regression.py`) work in `Decimal` to 50 significant digits and are checked against their closed forms. New page `trending:stability_chart_new`.
