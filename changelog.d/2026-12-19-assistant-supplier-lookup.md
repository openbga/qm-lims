---
date: 2026-12-19
type: added
impact: medium
title: A connected AI assistant can look up a supplier by its exact code, once an administrator allows it
area: Account access
link: assistants:access
pr: 249
---
**Assistant access** has one more look-up, **Suppliers**, off until an administrator signs it on. With it on, a connected assistant gives an exact supplier code and receives the code, the supplier's best qualification state as the **Qualification** column of the supplier list shows it that day (such as **Approved**, **Expiring soon**, **Awaiting approval** or **Revoked**, or none when no qualification is recorded) and the link to the supplier page. It returns nothing else: no name or location, materials, tests, dates, evidence or lots received. It reads only what the person's own supplier pages show, an unknown code and a supplier the person may not open give the same not-found answer, and **Assistant calls** records each look-up without the code asked for.

## Technical notes

- New MCP tool `find_supplier` (argument `code`, 1 to 60 characters; structured result `code`, `qualification` (string or null), `url`), matched exactly and listed by `tools/list` only while the `suppliers` group is in `AssistantAccess.lookups`. It applies the rule of the staff supplier pages (`suppliers.views.read_access`) and ranks qualifications as the list does (`suppliers.views.best_qualification`). Not-found answers, schema errors and the record of calls behave as for `find_reagent_lot`. No migration: the group is a new allowed value of the existing setting.
