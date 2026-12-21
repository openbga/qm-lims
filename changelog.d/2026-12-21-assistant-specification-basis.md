---
date: 2026-12-21
type: added
impact: low
title: A connected AI assistant can read the version in force and basis of a specification with its class of fields
area: Account access
link: assistants:access
---
With the **Specifications and methods** class of fields switched on, the **Specifications** look-up also returns the number of the approved version in force now, as the specification page shows it, and the basis of that version, as **Basis** on the version page shows it. Both are empty when no approved version applies now, such as when the only version is a draft, was withdrawn or has expired. A draft version's basis is never returned, and the tests and limits of a version still are not. Switching the class off removes both from the next answer of every open connection.

## Technical notes

- With `specifications_methods` on, `find_specification` adds `version_in_force` (an integer or null) and `basis` (a string or null) to its structured result, from the approved version that applies at the time of the call (`catalog.services.effective_revision`). Its output schema in `tools/list` always declares both as optional properties. No migration.
