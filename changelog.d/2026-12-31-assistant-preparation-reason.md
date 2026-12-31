---
date: 2026-12-31
type: added
impact: medium
title: A connected AI assistant can read the reason written in a sample preparation
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Preparations** look-up also returns the **Reason** of the sample preparation asked for, as the preparation page shows it. It says why that record was written: why the work was recorded, or in a correction or withdrawal why the earlier record was corrected or withdrawn. A **Current** record can be a correction itself: the answer does not say so, and its page names the earlier record under **Corrects**. If the class is already on in your laboratory, the reason is returned from the next call without a new signature. It can name people, lots and suppliers and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_preparation` adds `reason` (text) to the structured result. The output schema in `tools/list` always declares it as an optional property. No migration.
