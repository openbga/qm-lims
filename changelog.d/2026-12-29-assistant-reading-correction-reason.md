---
date: 2026-12-29
type: added
impact: medium
title: A connected AI assistant can read why a monitoring reading was corrected
area: Account access
link: assistants:access
---
While both **Results** and **Text that people wrote** are allowed under **Assistant access**, the **Monitoring samples** look-up returns, with each reading, the reason for its last correction. The monitoring sample page shows it under **Recorded** (where the window has room for that column). The reading that was replaced is not returned; the sample page shows it. If both classes are already on in your laboratory, these reasons are returned from the next call without a new signature. They can name people and quote the earlier reading, and whoever runs the assistant then holds them, so check first that your laboratory may share them.

## Technical notes

- With the classes `results` and `written_text` both on, `find_monitoring_sample` adds `correction_reason` (text, or null for a reading never corrected and a parameter not read) to each entry of `readings` in the structured result. The output schema in `tools/list` always declares it as an optional property. No migration.
