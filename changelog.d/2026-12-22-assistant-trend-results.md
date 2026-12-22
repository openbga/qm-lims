---
date: 2026-12-22
type: added
impact: medium
title: A connected AI assistant can read the latest results of a trend chart with the results class of fields
area: Account access
link: assistants:access
---
With the **Results** class of fields switched on, the **Trend charts** look-up also returns the latest 100 results of the chart, as the **Results** table of its page lists them: the test and lot, the study and time point or the culture medium lot, the result, and whether it failed or raised an out-of-trend alert, with the evaluation that covers the alert. The answer says when a result was judged by no approved version, and when the chart has older results, results not plotted or an open alert, so a partial list does not look complete. The rules broken, limits, acceptance criteria, findings, dates and people are never returned with them. If your laboratory already allows this class together with the **Trend charts** look-up, connected assistants receive the results from the upgrade on: an administrator can switch either off under **Assistant access**.

## Technical notes

- With the class `results` on, `find_trend_chart` adds `older_results`, `not_plotted`, `open_alert`, `results` (rows of `test`, `lot_number`, `study`, `time_point`, `medium_lot`, `result`, `result_note`, `judged`, `flag` and `evaluation`), `page` and `next_page` to its structured result, and takes an optional `page` argument. Its output schema in `tools/list` always declares them as optional properties. No migration.
