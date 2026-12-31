---
date: 2026-12-31
type: added
impact: medium
title: A connected AI assistant can read the reason written in a sampling record
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Samples** look-up also returns the reason written in the current sampling record of a lot sample, as **History** on the lot's requirements and sampling page shows it. It says why the sampling was recorded or, in a correction, why the earlier record was corrected: the answer does not say which, and **Sampling records** on that page name the record corrected. A record that covers several samples gives each of them the same reason. If the class is already on in your laboratory, the reason is returned from the next call without a new signature. It can name people, lots and suppliers and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_sample` adds `sampling_reason` (text, or null when the sample has no sampling record) to the structured result. The output schema in `tools/list` always declares it as an optional property. No migration.
