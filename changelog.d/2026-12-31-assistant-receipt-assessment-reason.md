---
date: 2026-12-31
type: added
impact: medium
title: A connected AI assistant can read why quality accepted or rejected a lot sample on receipt
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Samples** look-up also returns the reason quality signed when it assessed the receipt of a lot sample, as **History** of the sample page shows it. A sample whose receipt was not assessed, also because every check was as expected, has none. Once the sample is disposed of the answer no longer says whether it had been accepted or rejected: its page does, under **Assessed by quality**. If the class is already on in your laboratory, the reason is returned from the next call without a new signature. It can name people, lots and suppliers and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_sample` adds `receipt_assessment_reason` (text, or null while no assessment is signed) to the structured result. The output schema in `tools/list` always declares it as an optional property. No migration.
