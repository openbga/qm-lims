---
date: 2027-01-01
type: added
impact: medium
title: A connected AI assistant can read the source, protocol and report named in a method evidence record
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Method evidence** look-up also returns **Source of the procedure**, **Protocol** and **Report** as the page of the record shows them. If the class is already on in your laboratory, they are returned from the next call without a new signature. They are references as they were typed: the documents are not returned or checked. A source can name another laboratory, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_method_evidence` adds `procedure_source`, `protocol` and `report` to the structured result; the first two are null when none was written. The output schema in `tools/list` always declares them as optional properties. The transfer approach and the report link are not returned. No migration.
