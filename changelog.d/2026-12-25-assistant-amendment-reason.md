---
date: 2026-12-25
type: added
impact: medium
title: A connected AI assistant can read why a certificate was amended
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Certificates** look-up also returns the reason signed for the latest amendment, as **Versions** on the certificate page lists it. A certificate that was never amended has none, and a withdrawn certificate keeps it. The reasons for the first issue and earlier amendments, the remarks, and who signed and when are not returned. The class is off until an administrator signs it on; if it is already on in your laboratory, the reason is returned from the next call without a new signature. It can name lots, recipients, suppliers and people and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_certificate` adds `amendment_reason` to the structured result, beside `withdrawal_reason`. It is null for a certificate that was never amended. The output schema in `tools/list` always declares it as an optional property. No migration.
