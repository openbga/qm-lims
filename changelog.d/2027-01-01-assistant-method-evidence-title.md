---
date: 2027-01-01
type: added
impact: medium
title: A connected AI assistant can read the title of a method evidence record
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Method evidence** look-up also returns the title of the record, as the heading of its page shows it. If the class is already on in your laboratory, it is returned from the next call without a new signature. It can name products, customers and suppliers, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_method_evidence` adds `title` to the structured result. The output schema in `tools/list` always declares it as an optional property. No migration.
