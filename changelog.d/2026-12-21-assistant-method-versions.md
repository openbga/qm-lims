---
date: 2026-12-21
type: added
impact: low
title: A connected AI assistant can read the technique and procedure of a method's version in force with its class of fields
area: Account access
link: assistants:access
---
With the **Specifications and methods** class of fields switched on, the **Methods** look-up also returns the number of the approved version in force now, as the method page shows it, and the technique and controlled procedure (the document ID and revision of the written procedure) of that version, as **Technique** and **Controlled procedure** show them on the method page. All three are empty when no approved version applies now, such as when the only version is a draft, was withdrawn or has expired. Values from a draft or another version are never returned. The version's suitability evidence, summary, resources, calculation and other settings stay on the staff page. Switching the class off removes all three fields from the next answer of every open connection.

## Technical notes

- With `specifications_methods` on, `find_method` adds `version_in_force` (an integer or null), `technique` and `controlled_procedure` (strings or null) to its structured result, from the approved version that applies at the time of the call (`catalog.services.effective_revision`). Its output schema in `tools/list` always declares the three as optional properties. No migration.
