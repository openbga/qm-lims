---
date: 2026-12-28
type: added
impact: medium
title: A connected AI assistant can read why a qualification was revoked
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Qualifications** look-up also returns the reason signed when a qualification was revoked, as **History** on the qualification page shows it. A qualification that is not revoked has none. Who signed and when and the reasons it was recorded and approved are not returned. The class is off until an administrator signs it on; if it is already on in your laboratory, the reason is returned from the next call without a new signature. It is often about one person's work and can name people, instruments, suppliers and lots, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_qualification` adds `revocation_reason` to the structured result. It is null unless the state is Revoked. The output schema in `tools/list` always declares it as an optional property and describes what it does not say, and now also describes `scope`. Parts of the tool's description are shorter. No migration.
