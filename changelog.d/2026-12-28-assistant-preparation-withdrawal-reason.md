---
date: 2026-12-28
type: added
impact: medium
title: A connected AI assistant can read why a sample preparation was withdrawn
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Preparations** look-up also returns the record that withdraws a sample preparation, with its identifier, its staff page and the **Reason** that page shows. The withdrawal is returned whether the assistant asks for the preparation that was withdrawn, whose status is Superseded, or for the withdrawal itself. A current preparation has none, and neither has one that a correction followed: that correction can have been corrected again or withdrawn since, so an answer without a withdrawal does not say that the work stands. Follow **Corrected by** on the preparation page. The reasons of the first record and of corrections, the procedure, the work, and who withdrew it and when are not returned. The class is off until an administrator signs it on; if it is already on in your laboratory, the reason is returned from the next call without a new signature. It can name people, lots and suppliers and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_preparation` adds `withdrawal` (an object with `identifier`, `reason` and `url`) to the structured result. It is null when neither the record asked for nor the one that follows it is a withdrawal. The output schema in `tools/list` always declares it as an optional property. No migration.
