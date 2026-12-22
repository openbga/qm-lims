---
date: 2026-12-21
type: added
impact: medium
title: A connected AI assistant can read the result of a test with the results class of fields
area: Account access
link: assistants:access
---
An administrator can switch on a new class of fields, **Results**, with a reason and a signature. It is off at the start. With it on, the **Tests** look-up also returns the reportable result of the test with its unit, as **Reportable** on the test page shows it, with a note when that figure is the acceptance value of the units tested and not a content, and the conformity the page's status states: out of specification from submission on, conforms once reviewed, or conditional pass where a non-binary decision rule gives one. Under such a rule it also returns the **Statement of conformity**. No conformity comes back while any other result awaits review, or for an invalidated or superseded test, whose result is kept but no longer stands. The acceptance criteria, mean, replicates, readings, raw data, people and times are never returned with it. Switching the class off removes these fields from the next answer of every open connection.

## Technical notes

- The signed settings accept the class `results`. With it on, `find_test` adds `reportable_result`, `result_note` (set when the result is an acceptance value), `conformity` (`Out of specification`, `Conforms` or `Conditional pass`) and `statement_of_conformity` (`Pass`, `Conditional pass`, `Conditional fail` or `Fail`) to its structured result, each a string or null. Its output schema in `tools/list` always declares them as optional properties. No migration.
