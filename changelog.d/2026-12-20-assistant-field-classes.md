---
date: 2026-12-20
type: added
impact: medium
title: An administrator can let a connected AI assistant read a supplier's name and location
area: Account access
link: assistants:access
pr: 257
---
**Change assistant access** has a new setting, **Classes of fields allowed**. Its first class is **Suppliers and recipients**, off until an administrator signs it on with a reason. Look-ups still return record facts such as identifiers and states. With the class on, the **Suppliers** look-up also returns the supplier's name and location, as the supplier page shows them. Switching the class off removes them from the next answer of every open connection. **Assistant access** and its settings history name the classes allowed, and the approval page names those that an allowed look-up returns. The fields of the other classes are still to come.

## Technical notes

- Migration `assistants.0004_access_classes` adds `AssistantAccess.classes`, a list that is empty at the start. `assistants.services.change_access` requires a `classes` argument and refuses a class that is not in `assistants.lookups.CLASSES`, which has one class, `suppliers_recipients`. The settings audit event and signed content carry `classes`, and so does the `assistant.connection_approved` event.
- With `suppliers_recipients` on, `find_supplier` adds `name` and `location` to its structured result. Its output schema in `tools/list` always declares both as optional properties, so an answer fits a schema listed before the setting changed; only the description says whether they are returned. Other tools and their definitions are unchanged.
