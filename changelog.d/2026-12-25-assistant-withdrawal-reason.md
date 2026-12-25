---
date: 2026-12-25
type: added
impact: medium
title: A connected AI assistant can read why a certificate was withdrawn
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Certificates** look-up also returns the **Reason for withdrawal**, as the certificate page shows it. A certificate that is not withdrawn has none. The withdrawal reference, who withdrew it and when, and the reason for an amendment are never returned with it. The class is off until an administrator signs it on; if it is already on in your laboratory, the reason is returned from the next call without a new signature. It can name lots, recipients, suppliers and people and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_certificate` adds `withdrawal_reason` to the structured result. It is null unless the status is Withdrawn. The output schema in `tools/list` always declares it as an optional property. No migration.
