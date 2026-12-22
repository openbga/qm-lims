---
date: 2026-12-21
type: added
impact: low
title: A connected AI assistant can read the limits and rules in force of a trend chart with its class of fields
area: Account access
link: assistants:access
---
With the **Specifications and methods** class of fields switched on, the **Trend charts** look-up also returns the version of the chart's limits approved by quality and in force now, as **Limits in force** on the chart page shows it (**Rules in force** for a chart of stability results). It comes with its rules in words, its basis, where its limits come from (**Computed from a baseline of results** or **Entered**), the unit, the center line, the standard deviation and the lower and upper limits, as the chart and version pages show them. A chart of stability results has rules and no limits. No version comes back when none is in force now. A draft or another version, the results, the baseline and the out-of-trend alerts are never returned; the basis is text quality wrote, which can itself name a material, period or result. Switching the class off removes these fields from the next answer of every open connection.

## Technical notes

- With `specifications_methods` on, `find_trend_chart` adds `version_in_force` (integer), `limits_from`, `basis`, `unit`, `center_line`, `standard_deviation`, `lower_limit`, `upper_limit` (strings) and `rules` (array of strings) to its structured result. All are null when no approved version is in force at the time of the call; `limits_from` and the four figures are null for a chart of stability results, and a figure is null when the version sets none. Figures are exact decimal strings. `unit` is empty for a productivity ratio. Its output schema in `tools/list` always declares the new fields as optional properties. No migration.
