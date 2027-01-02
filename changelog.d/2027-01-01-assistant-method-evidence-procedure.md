---
date: 2027-01-01
type: added
impact: medium
title: A connected AI assistant can read the procedure studied in a method evidence record
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Method evidence** look-up also returns **Procedure studied** as the page of the record shows it: the controlled procedure the study was done with and its revision. If the class is already on in your laboratory, it is returned from the next call without a new signature. It is returned as it was typed, and the method version in force can follow another procedure or revision. Whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_method_evidence` adds `procedure_studied` to the structured result. The output schema in `tools/list` always declares it as an optional property. No migration.
