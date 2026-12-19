---
date: 2026-12-19
type: added
impact: medium
title: A connected AI assistant can look up a stability study by its exact identifier, once an administrator allows it
area: Account access
link: assistants:access
pr: 246
---
**Assistant access** has one more look-up, **Stability studies**, off until an administrator signs it on. With it on, a connected assistant gives an exact study identifier and receives the identifier, the state as the study list shows it (**Active**, **Completed** or **Terminated**), the protocol code and version, the number of the lot under study and the link to the study's page. It returns nothing else: no product, container closure, pulls, due dates, results, trends, shelf-life evaluations, reports or closing reason. It reads only what the person's own stability pages show, an unknown identifier and a study the person may not open give the same not-found answer, and **Assistant calls** records each look-up without the identifier asked for.

## Technical notes

- New MCP tool `find_stability_study` (structured result `identifier`, `state`, `protocol`, `lot_number`, `url`), taking one argument `identifier` (1 to 60 characters, matched exactly) and listed by `tools/list` only while the `stability` group is in `AssistantAccess.lookups`. It applies the rule of the staff study pages (`stability.views.access`) and never reads the pulls or their tests. Not-found answers, schema errors and the record of calls behave as for `find_certificate`. No migration: the group is a new allowed value of the existing setting.
