---
date: 2026-12-22
type: added
impact: medium
title: A connected AI assistant can read the readings of a monitoring sample with the results class of fields
area: Account access
link: assistants:access
---
With the **Results** class of fields switched on, the **Monitoring samples** look-up also returns the current readings of the sample, as the **Readings** table of its page shows them: each parameter, the reading with its unit and whether it is within the limits, beyond the alert level or beyond the action limit. A parameter not read is named without a reading, so a partly read sample does not look complete. The limits themselves, corrected originals, trend alerts, investigations, isolates, people, times and notes are never returned with them. If your laboratory already allows this class together with the **Monitoring samples** look-up, connected assistants receive the readings from the upgrade on: an administrator can switch either off under **Assistant access**.

## Technical notes

- With the class `results` on, `find_monitoring_sample` adds `readings` (rows of `code`, `name`, `applies_to`, `reading` and `judgement`, the last two null for a parameter not read), `page` and `next_page` to its structured result, and takes an optional `page` argument. Its output schema in `tools/list` always declares them as optional properties. No migration.
