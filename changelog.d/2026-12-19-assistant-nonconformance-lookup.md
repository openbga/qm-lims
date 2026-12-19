---
date: 2026-12-19
type: added
impact: medium
title: A connected AI assistant can find the records of a nonconformance by its exact number, once allowed
area: Account access
link: assistants:access
pr: 251
---
**Assistant access** has one more look-up, **Nonconformances**, off until an administrator signs it on. With it on, a connected assistant gives an exact nonconformance number such as NC-000123 and receives each out-of-specification investigation and impact assessment whose page shows that number: the quality system that holds it (**OpenBGA Lab Ops** for a delivered Lab Ops request), the kind of record, its identifier, its status and the link to its page, in pages of at most 50. A number corrected since or a Lab Ops request not yet delivered is not found, and it returns no link into the quality system, who recorded the nonconformance, dates or anything else of the records. It lists only the records the person's own investigation and assessment pages show, a number with none of those gives the same not-found answer as an unknown one, and **Assistant calls** records each look-up without the number asked for.

## Technical notes

- New MCP tool `find_nonconformance` (arguments `number`, 1 to 60 characters, and optional `page`, an integer from 1; structured result `number`, `records` with `system`, `kind`, `identifier`, `status` and `url` for each, `page` and `next_page`), matched exactly and listed by `tools/list` only while the `nonconformances` group is in `AssistantAccess.lookups`. A number matches as the record page shows it: an active, delivered `LabOpsRequest`, else the `Nonconformance` row as the signed conclusion kept it (`nonconformances.services.shown`). Investigation rows apply `analytical.views.access` and assessment rows `impact.views.access`; statuses are those of `find_investigation` and `find_impact_assessment`. A page past the last is a tool error naming the last page. No migration: the group is a new allowed value of the existing setting.
