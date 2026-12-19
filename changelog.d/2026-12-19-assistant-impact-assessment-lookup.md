---
date: 2026-12-19
type: added
impact: medium
title: A connected AI assistant can look up an impact assessment by its exact identifier, once an administrator allows it
area: Account access
link: assistants:access
pr: 250
---
**Assistant access** has one more look-up, **Impact assessments**, off until an administrator signs it on. With it on, a connected assistant gives an exact assessment identifier such as IA-12 and receives the identifier, the kind of failure assessed (such as **Equipment**, **Supplier** or **Other**), the status as the impact assessment list shows it (**Open**, **Concluded** or **Withdrawn**) and the link to the assessment page. It returns nothing else: no title or description, record named as the cause, dates, quality-system reference, records, decisions, holds or nonconformance, and **Concluded** does not say whether a record was found affected. It reads only what the person's own assessment pages show, an unknown identifier and an assessment the person may not open give the same not-found answer, and **Assistant calls** records each look-up without the identifier asked for.

## Technical notes

- New MCP tool `find_impact_assessment` (argument `identifier`, `IA-` and a record number, 1 to 21 characters; structured result `identifier`, `cause`, `status`, `url`), matched exactly and listed by `tools/list` only while the `impact_assessments` group is in `AssistantAccess.lookups`. It applies the rule of the staff assessment pages (`impact.views.access`) and states the status as the list does (`impact.services.status_of`). Not-found answers, schema errors and the record of calls behave as for `find_investigation`. No migration: the group is a new allowed value of the existing setting.
