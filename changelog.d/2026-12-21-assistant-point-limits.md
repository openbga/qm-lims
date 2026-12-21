---
date: 2026-12-21
type: added
impact: low
title: A connected AI assistant can read the limits in force of a monitoring point with its class of fields
area: Account access
link: assistants:access
---
With the **Specifications and methods** class of fields switched on, the **Monitoring points** look-up also returns the version of the point's alert levels and action limits approved by quality and in force now, as **Limits in force** on the point page shows it. It comes with the classification and trend rules of that version, as the point page shows them, and its basis, as **Basis of the limits** on the version page shows it. The parameters of that version come as its **Parameters** table shows them, in its order, in pages of at most 50. Each parameter has its samples, unit, result type, whether the limits are a maximum or a minimum, its alert level and its action limit. No version comes back when none is in force now. A draft or another version, the readings, excursions and trend alerts are never returned. Switching the class off removes these fields from the next answer of every open connection.

In the application: **Assistant access**

## Technical notes

- With `specifications_methods` on, `find_monitoring_point` adds `version_in_force` (integer), `classification`, `basis` (strings), `trend_rules` (array of strings), `parameters` (array of at most 50 objects with `code`, `name`, `applies_to`, `unit`, `result_type`, `limits_are` and `action_limit` strings and `alert_level`, a string or null), `page` and `next_page` to its structured result. All but `page` and `next_page` are null when no approved version is in force at the time of the call. Levels and limits are exact decimal strings. The tool takes an optional `page` argument, a whole number from 1. Its output schema in `tools/list` always declares the new fields as optional properties. No migration.
