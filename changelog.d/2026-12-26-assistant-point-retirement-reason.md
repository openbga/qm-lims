---
date: 2026-12-26
type: added
impact: medium
title: A connected AI assistant can read why a monitoring point was retired
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Monitoring points** look-up also returns the reason a point was retired, as the **Retired** notice of its page shows it. A point in use has none. The description, and who retired the point and when, are not returned. The class is off until an administrator signs it on; if it is already on in your laboratory, the reason is returned from the next call without a new signature. It can name places and people and quote results, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_monitoring_point` adds `retirement_reason` to the structured result, beside `name` and `area`. It is null while the point is in use. The output schema in `tools/list` always declares it as an optional property. No migration.
