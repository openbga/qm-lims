---
date: 2026-12-30
type: added
impact: medium
title: A connected AI assistant can read the procedure named in a sample preparation
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Preparations** look-up also returns **Procedure reference** and **Procedure version** of a sample preparation, as the preparation page shows them. They are returned as they were typed: the application does not check that the document exists, was approved or was in force. Each record returns its own, so read them with the status: a correction can have changed those of a **Superseded** record or a withdrawal followed, and a **Withdrawn** record repeats those of the record withdrawn. If the class is already on in your laboratory, they are returned from the next call without a new signature. They can name people, lots and suppliers, also while the classes for those are off, and whoever runs the assistant then holds them, so check first that your laboratory may share them.

## Technical notes

- With the class `written_text` on, `find_preparation` adds `procedure` and `procedure_version` (text) to the structured result. The output schema in `tools/list` always declares them as optional properties. No migration.
