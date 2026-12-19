---
date: 2026-12-18
type: added
impact: medium
title: A connected AI assistant can look up an out-of-specification investigation by its exact identifier, once allowed
area: Account access
link: assistants:access
pr: 243
---
**Assistant access** has a seventh look-up, **Investigations**, off until an administrator signs it on. A connected assistant gives an exact investigation identifier such as INV-12 and receives the identifier, the status as the investigation list shows it (such as **Phase I open · lot held**, **Phase II open · pull held**, **Closed · OOS confirmed** or **Closed · original invalidated**), the identifier and test code of the test that opened it, the number of the lot the tested material comes from (none for a cleaning sample) and the link to the investigation's page, and nothing else: no trigger, result, entries, conclusion, nonconformance, people or times. It reads only what the person's own testing pages show, an unknown investigation and one the person may not open give the same not-found answer, and **Assistant calls** records each look-up without the identifier asked for. Environmental excursion investigations (EI-) are not part of this look-up.

## Technical notes

- New MCP tool `find_investigation` (argument `identifier`, 1 to 22 characters, `INV-` and a canonical record number, matched exactly; structured result `identifier`, `status`, `test_identifier`, `test_code`, `lot_number` (string or null), `url`), listed by `tools/list` only while the **Investigations** group (`investigations` in `AssistantAccess.lookups`) is on. It applies the rule of the staff investigation pages (`analytical.views.access`). `status` is the text of `analytical/_investigation_status.html`; a test pins the two together for every branch. For an investigation of a stability pull or a reassessment (including additional testing), `lot_number` is the lot studied or reassessed. Lower case, leading zeros, spaces, non-ASCII digits and test identifiers answer as not found. No migration: the group is a new allowed value of the existing setting.
