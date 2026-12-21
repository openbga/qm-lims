---
date: 2026-12-21
type: added
impact: low
title: A connected AI assistant can read the suitability evidence of a method's version in force with its class of fields
area: Account access
link: assistants:access
---
With the **Specifications and methods** class of fields switched on, the **Methods** look-up also returns the suitability evidence of the approved version in force now, as the version's **Suitability** fact shows it on the method page: the kind of evidence (such as **Method validation**) and the report it names. When the version relies on an evidence record kept in the application, the look-up also returns the record's identifier, its state (**Approved**, or **Withdrawn** once quality withdraws it) and a link to its page. The record's title, characteristics and conclusion stay on its page. All of this is empty when no approved version applies now. Evidence from a draft or another version is never returned. Switching the class off removes these fields from the next answer of every open connection.

## Technical notes

- With `specifications_methods` on, `find_method` adds `suitability_kind` and `suitability_evidence` (strings or null) and `evidence_record` (an object with `identifier`, `state` and `url`, or null) to its structured result, from the approved version that applies at the time of the call. Its output schema in `tools/list` always declares the three as optional properties. No migration.
