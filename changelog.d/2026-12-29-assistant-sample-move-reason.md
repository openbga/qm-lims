---
date: 2026-12-29
type: added
impact: medium
title: A connected AI assistant can read why a lot sample was last moved
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Samples** look-up also returns the reason a lot sample was last moved to another storage location. The sample page shows it under **Custody** (where the window has room for that column) and **History**. The storage locations and the reasons of earlier moves are not returned. If the class is already on in your laboratory, this reason is returned from the next call without a new signature. It can name people, lots and suppliers and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_sample` adds `last_move_reason` (text, or null when no move is recorded) to the structured result. It keeps its value after the sample is disposed of. The output schema in `tools/list` always declares it as an optional property. No migration.
