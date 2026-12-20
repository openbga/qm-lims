---
date: 2026-12-19
type: added
impact: medium
title: A connected AI assistant can look up a monitoring point by its exact code
area: Account access
link: assistants:access
---
**Assistant access** has another look-up, **Monitoring points**, off until an administrator signs it on. With it on, a connected assistant gives the exact code of an environmental or utility monitoring point and receives the code, the kind (such as **Surface** or **Water**), the status as the monitoring point list's **Status** filter names it (**In use** or **Retired**), whether approved limits are in force (**Approved limits in force** or **No approved limits**), whether a draft version of the limits is pending and the link to the point page. It does not return the name, area, description, classification, limits or trend rules, the excursions and trend alerts waiting, the samples, dates or people, and **In use** does not say that nothing waits. It reads only what the person's own monitoring pages show, an unknown code and a point the person may not open give the same not-found answer, and **Assistant calls** records each look-up without the code asked for.

## Technical notes

- New MCP tool `find_monitoring_point` (argument `code`, 1 to 40 characters, matched exactly and case-sensitively; structured result `code`, `kind`, `status`, `limits`, `draft_pending`, `url`), listed by `tools/list` only while the `monitoring_points` group is in `AssistantAccess.lookups`. It applies the rule of the staff monitoring pages (`monitoring.views.access`) and judges the limits with `monitoring.services.current_limits`, as the point page does. Not-found answers, schema errors and the record of calls behave as for `find_monitoring_sample`. No migration: the group is a new allowed value of the existing setting.
