---
date: 2026-12-31
type: added
impact: medium
title: A connected AI assistant can read why a stability study was started
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Stability studies** look-up also returns the reason written when the study was started, as **History** on the study page shows it. It is not signed and stays as written when the study is closed. Who started the study and when, and the reasons recorded on its pulls, are not returned. If the class is already on in your laboratory, the reason is returned from the next call without a new signature. It can name lots, suppliers and people and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_stability_study` adds `starting_reason` (text, or null when no reason is recorded) to the structured result, beside `closing_reason`. The output schema in `tools/list` always declares it as an optional property. No migration.
