---
date: 2026-12-18
type: added
impact: medium
title: A connected AI assistant can look up a specification or a test method by its exact code, once an administrator allows it
area: Account access
link: assistants:access
pr: 244
---
**Assistant access** has two more look-ups, **Specifications** and **Methods**, each off until an administrator signs it on. With **Specifications** on, a connected assistant gives an exact specification code and receives the code, the material code, the stage, the status as the specification list shows it (**Has approved version** or **No approved version**), whether a draft version is pending and the link to the specification's page. With **Methods** on, it gives an exact method code and receives the code, the status as the method list shows it, whether a draft version is pending and the link to the method's page. Neither returns anything else: no title, scope, basis, tests, limits, technique, procedure reference, suitability evidence, resources or proficiency testing. Each reads only what the person's own specification and method pages show, an unknown code and a record the person may not open give the same not-found answer, and **Assistant calls** records each look-up without the code asked for.

## Technical notes

- New MCP tools `find_specification` (structured result `code`, `material_code`, `stage`, `status`, `draft_pending`, `url`) and `find_method` (structured result `code`, `status`, `draft_pending`, `url`), each taking one argument `code` (1 to 60 characters, matched exactly) and listed by `tools/list` only while its group (`specifications` or `methods` in `AssistantAccess.lookups`) is on. Both apply the rule of the staff catalog pages (`catalog.web.read_access`). Not-found answers, schema errors and the record of calls behave as for `find_sampling_plan`. No migration: each group is a new allowed value of the existing setting.
