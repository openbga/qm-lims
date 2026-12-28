---
date: 2026-12-28
type: added
impact: medium
title: A connected AI assistant can read why an aliquot was withdrawn
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Aliquots** look-up also returns the reason an aliquot was withdrawn as recorded in error, which the aliquot page shows under **Custody** (where the window has room for that column) and **History**. An aliquot in any other state has none. The reasons an aliquot was used up, disposed of or moved, what it is for, its quantity, its container, and who withdrew it and when are not returned. The class is off until an administrator signs it on; if it is already on in your laboratory, the reason is returned from the next call without a new signature. It can name people, lots and suppliers and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_aliquot` adds `withdrawal_reason` (text, or null unless the state is Withdrawn) to the structured result. The output schema in `tools/list` always declares it as an optional property. No migration.
