---
date: 2026-12-29
type: added
impact: medium
title: A connected AI assistant can read the work performed in a sample preparation
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Preparations** look-up also returns **Work performed** of a sample preparation, as the preparation page shows it. Each record returns its own text, so read it with the status: a correction can have changed the work of a **Superseded** record or a withdrawal followed, and a **Withdrawn** record repeats the work that was withdrawn. The procedure and who prepared or recorded it and when are not returned. If the class is already on in your laboratory, the text is returned from the next call without a new signature. It can name people, lots and suppliers and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_preparation` adds `work` (text) to the structured result. The output schema in `tools/list` always declares it as an optional property. No migration.
