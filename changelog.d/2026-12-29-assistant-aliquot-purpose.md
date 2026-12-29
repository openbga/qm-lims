---
date: 2026-12-29
type: added
impact: medium
title: A connected AI assistant can read what an aliquot is for
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Aliquots** look-up also returns what the person who recorded an aliquot wrote under **What it is for**, as the aliquot page shows it. The text never changes, so it does not say what was done with the aliquot. Its quantity and container and who took it are not returned. If the class is already on in your laboratory, the text is returned from the next call without a new signature. It can name people, lots and suppliers and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_aliquot` adds `purpose` (text) to the structured result. The output schema in `tools/list` always declares it as an optional property. No migration.
