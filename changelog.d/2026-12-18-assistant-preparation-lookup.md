---
date: 2026-12-18
type: added
impact: medium
title: A connected AI assistant can look up a sample preparation by its exact identifier, once an administrator allows it
area: Account access
link: assistants:access
pr: 241
---
**Assistant access** has a fifth look-up, **Preparations**, off until an administrator signs it on. A connected assistant gives an exact preparation identifier such as PREP-12 and receives the identifier, the status the preparation page shows (**Current**, **Superseded** or **Withdrawn**), the reference of the sample prepared, the identifier of the aliquot prepared (none when the work was on the sample itself), the lot number and the link to the preparation's page, and nothing else: no procedure, work performed, reason, people or times. It reads only what the person's own preparation pages show, an unknown preparation and one the person may not open give the same not-found answer, and **Assistant calls** records each look-up without the identifier asked for.

## Technical notes

- New MCP tool `find_preparation` (argument `identifier`, 1 to 23 characters, `PREP-` and a canonical record number, matched exactly; structured result `identifier`, `status`, `sample_reference`, `aliquot_identifier` (string or null), `lot_number`, `url`), listed by `tools/list` only while the **Preparations** group (`preparations` in `AssistantAccess.lookups`) is on. Lower case, leading zeros, spaces and non-ASCII digits answer as not found. Not-found answers, schema errors and the record of calls (`tools/call find_preparation`) behave as for `find_sample`. No migration: the group is a new allowed value of the existing setting.
