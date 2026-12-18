---
date: 2026-12-18
type: added
impact: medium
title: A connected AI assistant can look up a sampling plan by its exact code, once an administrator allows it
area: Account access
link: assistants:access
pr: 240
---
**Assistant access** has a fourth look-up, **Sampling plans**, off until an administrator signs it on. A connected assistant gives an exact plan code and receives the code, the material code, the stage, the plan's status as the sampling plan list shows it (**Has approved version** or **No approved version**), whether a draft version is pending and the link to the plan's page, and nothing else: no title, instructions, rationale or version content. It reads only what the person's own plan pages show, an unknown plan and one the person may not open give the same not-found answer, and **Assistant calls** records each look-up without the code asked for.

## Technical notes

- New MCP tool `find_sampling_plan` (argument `code`, 1 to 60 characters, matched exactly; structured result `code`, `material_code`, `stage`, `status`, `draft_pending`, `url`), listed by `tools/list` only while the **Sampling plans** group (`sampling_plans` in `AssistantAccess.lookups`) is on. Not-found answers, schema errors and the record of calls (`tools/call find_sampling_plan`) behave as for `find_sample`. No migration: the group is a new allowed value of the existing setting.
