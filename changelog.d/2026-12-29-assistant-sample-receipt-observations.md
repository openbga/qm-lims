---
date: 2026-12-29
type: added
impact: medium
title: A connected AI assistant can read the observations written on the receipt of a lot sample
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Samples** look-up also returns what the person who recorded the receipt of a lot sample wrote under **Observations**, as the sample page shows it. The result of each check on receipt and the reason signed with the assessment of the receipt are not returned. If the class is already on in your laboratory, the observations are returned from the next call without a new signature. They can name people, lots and suppliers and quote results, also while the classes for those are off, and whoever runs the assistant then holds them, so check first that your laboratory may share them.

## Technical notes

- With the class `written_text` on, `find_sample` adds `receipt_observations` (text, or null when no receipt is recorded or nothing was written) to the structured result. The output schema in `tools/list` always declares it as an optional property. No migration.
