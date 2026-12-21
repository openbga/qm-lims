---
date: 2026-12-20
type: added
impact: low
title: A connected AI assistant can read the scope of a specification with the specifications and methods class
area: Account access
link: assistants:access
pr: 260
---
With the **Specifications and methods** class of fields switched on, the **Specifications** look-up also returns the scope of the specification: **general**, or the market or customer overlay it applies to, as **Scope** on its page shows it. An overlay can name a customer, so the scope is off with the rest of the class until an administrator switches it on. Switching the class off removes the scope from the next answer of every open connection.

## Technical notes

- With `specifications_methods` on, `find_specification` adds `scope` (a string) to its structured result beside `title`. Its output schema in `tools/list` always declares `scope` as an optional property. No migration.
