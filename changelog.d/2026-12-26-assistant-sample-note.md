---
date: 2026-12-26
type: added
impact: medium
title: A connected AI assistant can read the note of a monitoring sample and why it has no reading
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Monitoring samples** look-up also returns the **Note** written when the sample was logged and, when no reading could be made, **Why there is no reading**, as the sample page shows them. Each is empty when nothing was written. The class is off until an administrator signs it on; if it is already on in your laboratory, both are returned from the next call without a new signature. A note can name the person sampled, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_monitoring_sample` adds `note` and `no_reading_reason` to the structured result. Each is null when nothing was written. The output schema in `tools/list` always declares them as optional properties. No migration.
