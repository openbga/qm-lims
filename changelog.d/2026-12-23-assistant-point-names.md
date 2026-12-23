---
date: 2026-12-23
type: added
impact: medium
title: A connected AI assistant can read the name and area of a monitoring point
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Monitoring points** look-up also returns the name and area of the point, exactly as they were typed and as its page shows them. The description and the reason a point was retired are never returned. The class is off until an administrator signs it on; if it is already on in your laboratory, the name and area are returned from the next call without a new signature. A name can say who is sampled at a personnel point, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_monitoring_point` adds `name` and `area` to the structured result. The output schema in `tools/list` always declares them as optional properties. No migration.
