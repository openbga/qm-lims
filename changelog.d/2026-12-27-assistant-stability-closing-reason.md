---
date: 2026-12-27
type: added
impact: medium
title: A connected AI assistant can read why a stability study was completed or terminated
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Stability studies** look-up also returns the reason signed when the study was completed or terminated, as **History** on the study page shows it. An active study has none. Who signed and when, the reason the study was started and the reasons recorded on its pulls are not returned. The class is off until an administrator signs it on; if it is already on in your laboratory, the reason is returned from the next call without a new signature. It can name lots, suppliers and people and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_stability_study` adds `closing_reason` to the structured result. It is null while the study is active. The output schema in `tools/list` always declares it as an optional property, and now also describes how to read `results`, `status` and `reported`. No migration.
