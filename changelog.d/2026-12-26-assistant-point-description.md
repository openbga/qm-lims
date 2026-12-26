---
date: 2026-12-26
type: added
impact: medium
title: A connected AI assistant can read the description of a monitoring point
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Monitoring points** look-up also returns the description of the point: where exactly it is and how it is sampled, as its page shows it. It is empty when none was written. The class is off until an administrator signs it on; if it is already on in your laboratory, the description is returned from the next call without a new signature. It can name places and people, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_monitoring_point` adds `description` to the structured result, beside `name`, `area` and `retirement_reason`. It is null when none was written. The output schema in `tools/list` always declares it as an optional property. No migration.
