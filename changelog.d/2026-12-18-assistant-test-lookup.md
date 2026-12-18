---
date: 2026-12-18
type: added
impact: medium
title: A connected AI assistant can look up an analytical test by its exact identifier, once an administrator allows it
area: Account access
link: assistants:access
pr: 242
---
**Assistant access** has a sixth look-up, **Tests**, off until an administrator signs it on. A connected assistant gives an exact test identifier such as T-12 and receives the identifier, the test code, the kind (such as **Original** or **Retest**), the state in testing (**Open**, **Not tested · supplier result**, **Awaiting review**, **Reviewed**, **Invalidated**, **Superseded** or **Not completed**), the number of the lot the tested material comes from (none for a cleaning sample) and the link to the test's page, and nothing else: no result, whether it conforms, observations, people or times. It reads only what the person's own testing pages show, an unknown test and one the person may not open give the same not-found answer, and **Assistant calls** records each look-up without the identifier asked for.

## Technical notes

- New MCP tool `find_test` (argument `identifier`, 1 to 20 characters, `T-` and a canonical record number, matched exactly; structured result `identifier`, `test_code`, `kind`, `state`, `lot_number` (string or null), `url`), listed by `tools/list` only while the **Tests** group (`tests` in `AssistantAccess.lookups`) is on. It applies the rule of the staff test page (`analytical.views.access`). `state` is the test's state in testing, without whether the result conforms: where the staff test page's status says **Out of specification · awaiting review** or **Out of specification · reviewed**, the look-up gives `Awaiting review` or `Reviewed`; an open lot test whose requirement a supplier's certificate result is proposed or accepted for reads `Not tested · supplier result` (`analytical.contracts.supplier_standing`). For a test of a stability pull or a reassessment (including additional testing), `lot_number` is the lot studied or reassessed; the test is not part of that lot's record. Lower case, leading zeros, spaces and non-ASCII digits answer as not found. No migration: the group is a new allowed value of the existing setting.
