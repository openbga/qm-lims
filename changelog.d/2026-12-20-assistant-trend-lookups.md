---
date: 2026-12-20
type: added
impact: medium
title: A connected AI assistant can look up a trend chart or an out-of-trend evaluation by its exact identifier
area: Account access
link: assistants:access
pr: 255
---
**Assistant access** has two more look-ups, **Trend charts** and **Out-of-trend evaluations**, each off until an administrator signs it on. With them on, a connected assistant gives the exact identifier of a trend chart (**TC-** and a number) and receives the identifier, the kind (**Release results**, **Stability results** or **Media performance**), the test code, whether an approved version of the limits or rules is in force (**Approved version in force** or **No approved version**), whether a draft version is pending and the link to the chart page; or the exact identifier of an out-of-trend evaluation (**OOT-** and a number) and receives the identifier, the status (**Open** or **Concluded**), the identifier of its chart and the link to the evaluation page. They do not return the material or medium, results, limits, rules, the alerts waiting or covered, findings, outcome, references, dates or people, and **Approved version in force** does not say that no alert waits. They read only what the person's own trend pages show, an unknown identifier and a record the person may not open give the same not-found answer, and **Assistant calls** records each look-up without the identifier asked for.

## Technical notes

- New MCP tools `find_trend_chart` (argument `identifier`, 1 to 21 characters, `TC-` and a canonical record number; structured result `identifier`, `kind`, `test_code`, `version`, `draft_pending`, `url`) and `find_trend_evaluation` (argument `identifier`, 1 to 22 characters, `OOT-` and a canonical record number; structured result `identifier`, `status`, `chart`, `url`), listed by `tools/list` only while the `trend_charts` or `trend_evaluations` group is in `AssistantAccess.lookups`. Both apply the rule of the staff trend pages, now one function, `trending.views.access`, that the pages call too. Not-found answers, schema errors and the record of calls behave as for `find_excursion_investigation`. No migration: the groups are new allowed values of the existing setting.
