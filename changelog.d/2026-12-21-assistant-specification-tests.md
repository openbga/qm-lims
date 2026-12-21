---
date: 2026-12-21
type: added
impact: low
title: A connected AI assistant can read the tests of a specification's version in force with its class of fields
area: Account access
link: assistants:access
pr: 265
---
With the **Specifications and methods** class of fields switched on, the **Specifications** look-up also returns the tests of the approved version in force now, in the order of the **Tests and acceptance criteria** table on the version page: for each, the position, test code, name, method code, type of result, acceptance criterion with its limits and unit, rounding and whether the test is required. Tests come in pages of at most 50. None are returned when no approved version applies now, and never the tests of a draft or another version. The acceptance criterion is the text of that table, so a decision rule comes with its uncertainty U and coverage factor k, and a table in stages or a sampling plan with its summary. The replication, retests, rows of a table in stages and where U was evaluated, and a method's procedure and evidence, stay on the staff pages. Switching the class off removes the tests from the next answer of every open connection.

## Technical notes

- With `specifications_methods` on, `find_specification` adds `tests` (an array of at most 50 objects with `position`, `code`, `name`, `method`, `result_type`, `criterion`, `rounding` and `required`, or null when no approved version applies), `page` and `next_page` to its structured result. It takes an optional `page` argument (an integer from 1); a page beyond the last is a tool error, and without the class or a version in force only page 1 exists. Its output schema in `tools/list` always declares the new properties as optional. No migration.
