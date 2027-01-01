---
date: 2027-01-01
type: added
impact: medium
title: A connected AI assistant can read the deviations stated in a method evidence record
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Method evidence** look-up also returns the **Deviations** of the record, as its page shows them: deviations from the protocol and criteria that were not met, with how each was assessed. If the class is already on in your laboratory, they are returned from the next call without a new signature. They can name people, suppliers and lots and quote results, and whoever runs the assistant then holds them, so check first that your laboratory may share them.

## Technical notes

- With the class `written_text` on, `find_method_evidence` adds `deviations` to the structured result, null when none were written. The output schema in `tools/list` always declares it as an optional property. No migration.
