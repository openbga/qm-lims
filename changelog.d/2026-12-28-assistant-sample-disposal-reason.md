---
date: 2026-12-28
type: added
impact: medium
title: A connected AI assistant can read why a lot sample was disposed of
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Samples** look-up also returns the reason a lot sample was disposed of, which the sample page shows under **Custody** (where the window has room for that column) and **History**. A sample in any other state has none. How the sample was disposed of, what the checks on receipt found, its quantity, the reasons it was moved, and who disposed of it and when are not returned. The class is off until an administrator signs it on; if it is already on in your laboratory, the reason is returned from the next call without a new signature. It can name people, lots and suppliers and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_sample` adds `disposal_reason` (text, or null unless the state is Disposed of) to the structured result. The output schema in `tools/list` always declares it as an optional property. No migration.
