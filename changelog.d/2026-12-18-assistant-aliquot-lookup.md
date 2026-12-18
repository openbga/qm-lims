---
date: 2026-12-18
type: added
impact: medium
title: A connected AI assistant can look up an aliquot by its exact identifier, once an administrator allows it
area: Account access
link: assistants:access
pr: 239
---
**Assistant access** has a third look-up, **Aliquots**, off until an administrator signs it on. A connected assistant gives an exact aliquot identifier and receives the identifier, the aliquot's handling state (stored, used up, disposed of or withdrawn), the reference of the sample it came from, the number of its lot and the link to the aliquot's page, and nothing else. It reads only what the person's own aliquot pages show, an unknown aliquot and one the person may not open give the same not-found answer, and **Assistant calls** records each look-up without the identifier asked for.

## Technical notes

- New MCP tool `find_aliquot` (argument `identifier`, 1 to 120 characters, matched exactly; structured result `identifier`, `state`, `sample_reference`, `lot_number`, `url`), listed by `tools/list` only while the **Aliquots** group (`aliquots` in `AssistantAccess.lookups`) is on. Not-found answers, schema errors and the record of calls (`tools/call find_aliquot`) behave as for `find_sample`. No migration: the group is a new allowed value of the existing setting.
