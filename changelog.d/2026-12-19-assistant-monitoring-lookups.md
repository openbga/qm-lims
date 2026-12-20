---
date: 2026-12-19
type: added
impact: medium
title: A connected AI assistant can look up a monitoring sample or an excursion investigation by its exact identifier
area: Account access
link: assistants:access
---
**Assistant access** has two more look-ups, **Monitoring samples** and **Excursion investigations**, each off until an administrator signs it on. With **Monitoring samples** on, a connected assistant gives an exact sample identifier such as MS-12 and receives the identifier, the code of the monitoring point, the state as the monitoring sample list shows it (**Awaiting readings**, **Awaiting review** or **Reviewed**) and the link to the sample page. It does not return the readings, whether a reading is beyond an alert level or action limit, the limits, dates, people or note, and **Reviewed** does not say that the sample met its limits. With **Excursion investigations** on, an exact identifier such as EI-12 returns the identifier, the status (**Open** or **Concluded**) and the link to the investigation page, without the outcome the staff pages show once concluded, the findings, the conclusion, the excursions and trend alerts covered, the isolates, dates, people or quality-system reference. Both read only what the person's own monitoring pages show, an unknown identifier and a record the person may not open give the same not-found answer, and **Assistant calls** records each look-up without the identifier asked for.

## Technical notes

- New MCP tools `find_monitoring_sample` (argument `identifier`, `MS-` and a record number, 1 to 21 characters; structured result `identifier`, `point_code`, `state`, `url`) and `find_excursion_investigation` (argument `identifier`, `EI-` and a record number, 1 to 21 characters; structured result `identifier`, `status`, `url`), matched exactly and listed by `tools/list` only while the `monitoring_samples` or `excursion_investigations` group is in `AssistantAccess.lookups`. Both apply the rule of the staff monitoring pages (`monitoring.views.access`, reading `monitoring.services.READ_ROLES`). Not-found answers, schema errors and the record of calls behave as for `find_impact_assessment`. No migration: the groups are new allowed values of the existing setting.
