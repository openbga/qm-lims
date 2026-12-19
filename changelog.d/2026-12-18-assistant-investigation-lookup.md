---
date: 2026-12-18
type: added
impact: medium
title: A connected AI assistant can look up an out-of-specification investigation by its exact identifier, once allowed
area: Account access
link: assistants:access
pr: 243
---
**Assistant access** has a seventh look-up, **Investigations**, off until an administrator signs it on. A connected assistant gives an exact investigation identifier such as INV-12 and receives the identifier, the status (such as **Phase I open · lot held** or **Phase II open · pull held** as the investigation list shows it, then **Closed**), the identifier and test code of the test it investigates, the number of the lot the tested material comes from (none for a cleaning sample) and the link to the investigation's page, and nothing else: no trigger, result, entries, people or times, and not whether the conclusion confirmed the result or invalidated it. Finding an investigation does tell that the test had a result that did not meet its acceptance criteria or readings outside the limits, which the **Tests** look-up alone does not; and with **Tests** also on, the state of that test (**Invalidated**, or still **Reviewed**) can show how a closed investigation concluded. It reads only what the person's own testing pages show, an unknown investigation and one the person may not open give the same not-found answer, and **Assistant calls** records each look-up without the identifier asked for. Environmental excursion investigations (EI-) are not part of this look-up.

## Technical notes

- New MCP tool `find_investigation` (argument `identifier`, 1 to 22 characters, `INV-` and a canonical record number, matched exactly; structured result `identifier`, `status`, `test_identifier`, `test_code`, `lot_number` (string or null), `url`), listed by `tools/list` only while the **Investigations** group (`investigations` in `AssistantAccess.lookups`) is on. It applies the rule of the staff investigation pages (`analytical.views.access`). While the investigation is open, `status` is the text of `analytical/_investigation_status.html`; a test pins the two together for every branch. Once it is concluded, `status` is `Closed` where the staff pages say **Closed · OOS confirmed** or **Closed · original invalidated**. For an investigation of a stability pull or a reassessment (including additional testing), `lot_number` is the lot studied or reassessed; the investigation is not part of that lot's record. Lower case, leading zeros, spaces, non-ASCII digits, test identifiers and `EI-` identifiers answer as not found. No migration: the group is a new allowed value of the existing setting.
