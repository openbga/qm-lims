---
date: 2026-12-28
type: added
impact: medium
title: A connected AI assistant can read why an aliquot was used up or disposed of
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Aliquots** look-up returns the reason an aliquot was used up or disposed of, as it already does for one withdrawn as recorded in error. The aliquot page shows it under **Custody** (where the window has room for that column) and **History**. If the class is already on in your laboratory, these reasons are returned from the next call without a new signature. They can name people, lots and suppliers and quote results, also while the classes for those are off, and whoever runs the assistant then holds them, so check first that your laboratory may share them.

## Technical notes

- With the class `written_text` on, `find_aliquot` adds `used_up_reason` and `disposal_reason` beside `withdrawal_reason` (each text, or null unless the aliquot ended that way) to the structured result. The output schema in `tools/list` always declares them as optional properties. No migration.
