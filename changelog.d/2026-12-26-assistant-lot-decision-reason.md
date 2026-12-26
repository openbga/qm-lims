---
date: 2026-12-26
type: added
impact: medium
title: A connected AI assistant can read why a lot was rejected or cancelled
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Lots** look-up also returns the **Reason** signed when a lot was rejected, or cancelled as received in error, as the lot page shows it. A lot in quarantine has none. The reason signed with a release is not returned, because the lot page does not show it. The grounds of a rejection, the record in the quality system, the tests at the rejection, what stood in the way of release, and who signed and when are not returned either. The class is off until an administrator signs it on; if it is already on in your laboratory, the reason is returned from the next call without a new signature. It can name lots, suppliers and people and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_lot` adds `decision_reason` to the structured result. It is null unless the lot is rejected or cancelled. The output schema in `tools/list` always declares it as an optional property. No migration.
