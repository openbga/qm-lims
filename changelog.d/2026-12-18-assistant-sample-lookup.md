---
date: 2026-12-18
type: added
impact: medium
title: A connected AI assistant can look up a sample's handling state by its exact reference, once an administrator allows it
area: Account access
link: assistants:access
pr: 238
---
**Assistant access** has a second look-up, **Samples**, off until an administrator signs it on. A connected assistant gives an exact sample reference and receives the reference, the sample's handling state, the number of its lot and the link to the sample's page, and nothing else. It reads only what the person's own sample pages show, an unknown sample and one the person may not open give the same not-found answer, and **Assistant calls** records each look-up without the reference asked for.

## Technical notes

- New MCP tool `find_sample` (argument `reference`, 1 to 80 characters, matched exactly; structured result `reference`, `state`, `lot_number`, `url`), listed by `tools/list` only while the **Samples** group (`samples` in `AssistantAccess.lookups`) is on. Not-found answers, schema errors and the record of calls (`tools/call find_sample`) behave as for `find_lot`. No migration: the group is a new allowed value of the existing setting.
