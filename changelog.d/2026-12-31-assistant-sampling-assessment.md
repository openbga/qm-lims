---
date: 2026-12-31
type: added
impact: medium
title: A connected AI assistant can read what quality decided on a sampling deviation, and why
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Samples** look-up also returns whether quality accepted or rejected the deviation in the current sampling record of a lot sample, with the reason signed for it, as **Sampling records** and **History** on the lot's requirements and sampling page show them. Both are empty when that record states no deviation and while a deviation awaits assessment, also after a correction that still states one. If the class is already on in your laboratory, both are returned from the next call without a new signature. The reason can name people, lots and suppliers and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_sample` adds `sampling_assessment` (`Accepted by quality`, `Rejected by quality` or null) and `sampling_assessment_reason` (text or null) to the structured result, both null until the deviation of the current sampling record is assessed. The output schema in `tools/list` always declares them as optional properties. No migration.
