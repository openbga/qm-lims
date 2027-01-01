---
date: 2027-01-01
type: added
impact: medium
title: A connected AI assistant can read the summary of the test method version in force
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Methods** look-up also returns the number of the approved version in force now with its **Summary**, as the method page shows it. If the class is already on in your laboratory, the summary is returned from the next call without a new signature. It can name people and suppliers and quote results, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_method` adds `version_in_force` and `summary` to the structured result. `summary` is null when none was written, and both are null when no approved version is in force now. Nothing of a draft or another version is returned. `version_in_force` is also returned with the class `specifications_methods`, as before. The output schema in `tools/list` always declares both as optional properties. No migration.
