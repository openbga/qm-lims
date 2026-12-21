---
date: 2026-12-21
type: added
impact: low
title: A connected AI assistant can read the suitable resources of a method's version in force with its class of fields
area: Account access
link: assistants:access
---
With the **Specifications and methods** class of fields switched on, the **Methods** look-up also returns the instruments, reagents, reference standards and prepared solutions the approved version in force now lists as suitable, in the order of its **Suitable instruments, reagents and standards** table on the method page. Each comes with its name, its kind (such as **Instrument category**), its use (**Recorded with every result** or **May be used**) and whether an instrument must also be qualified for the method. What the laboratory register holds now for each line stays on the page. The list is empty when the version lists none, and no list comes back when no approved version applies now. Resources of a draft or another version are never returned. Switching the class off removes them from the next answer of every open connection.

## Technical notes

- With `specifications_methods` on, `find_method` adds `resources` to its structured result: null when no approved version applies at the time of the call, otherwise an array of at most 20 objects with `name`, `kind` and `use` (strings) and `qualified_for_method` (boolean). Its output schema in `tools/list` always declares it as an optional property. No migration.
