---
date: 2026-12-20
type: added
impact: medium
title: A connected AI assistant can read the title of a specification or test method, with a new class of fields
area: Account access
link: assistants:access
pr: 259
---
**Change assistant access** offers a second class of fields, **Specifications and methods**. With it switched on, the **Specifications** and **Methods** look-ups also return the title of the specification or test method, as its page shows it. No version's basis, tests, limits or procedure is returned. Switching the class off removes the title from the next answer of every open connection.

## Technical notes

- With `specifications_methods` on, `find_specification` and `find_method` add `title` (a string) to their structured result. Their output schemas in `tools/list` always declare `title` as an optional property, so an answer fits a schema listed before the setting changed; only the description says whether it is returned. No migration.
