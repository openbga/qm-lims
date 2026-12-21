---
date: 2026-12-21
type: added
impact: low
title: A connected AI assistant can read the version in force and basis of a specification with its class of fields
area: Account access
link: assistants:access
pr: 261
---
With the **Specifications and methods** class of fields switched on, the **Specifications** look-up also returns the number of the approved version in force now, as the specification page shows it, and the basis of that version, as **Basis** on the version page shows it. Neither is returned when no approved version applies now, such as when the only version is a draft, was withdrawn or has expired. Only the basis of the version in force is returned, never that of a draft or another version, and the tests and limits of a version still are not. A basis can name a customer or contract, so it is off with the rest of the class until an administrator switches it on. Switching the class off removes both from the next answer of every open connection.

## Technical notes

- With `specifications_methods` on, `find_specification` adds `version_in_force` (an integer or null) and `basis` (a string or null) to its structured result, from the approved version that applies at the time of the call (`catalog.services.effective_revision`). Its output schema in `tools/list` always declares both as optional properties. No migration.
