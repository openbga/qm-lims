---
date: 2026-12-31
type: added
impact: medium
title: A connected AI assistant can read the deviation recorded when a lot sample was taken
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Samples** look-up also returns the deviation in the current sampling record of a lot sample, as **Sampling records** on the lot's requirements and sampling page shows it. A corrected record gives the text of its correction, and a record that covers several samples gives each of them the same text. The answer does not say whether quality accepted the deviation: that page does. If the class is already on in your laboratory, the deviation is returned from the next call without a new signature. It can name people, lots and suppliers and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_sample` adds `sampling_deviation` (text, or null when the current sampling record states none or there is no such record) to the structured result. The output schema in `tools/list` always declares it as an optional property. No migration.
