---
date: 2026-12-22
type: added
impact: medium
title: A connected AI assistant can read the reviewed results of a stability study with the results class of fields
area: Account access
link: assistants:access
---
With the **Results** class of fields switched on, the **Stability studies** look-up also returns the reviewed results of the study, as the **Results** tables of its page show them: each storage condition, time point and test with its result and whether it conforms, fails or is still open. A time point without a result says why, such as not pulled yet, missed or in testing, so a study under way does not look complete. The acceptance criteria, results that await review, investigations, trend alerts, shelf-life evaluations, dates and people are never returned with them. If your laboratory already allows this class together with the **Stability studies** look-up, connected assistants receive the results from the upgrade on: an administrator can switch either off under **Assistant access**.

## Technical notes

- With the class `results` on, `find_stability_study` adds `results` (rows of `condition`, `time_point`, `test_code`, `test_name`, `status` and `reported`, a list of results with the four result fields of `find_test`), `page` and `next_page` to its structured result, and takes an optional `page` argument. Its output schema in `tools/list` always declares them as optional properties. No migration.
