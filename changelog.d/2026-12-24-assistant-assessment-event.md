---
date: 2026-12-24
type: added
impact: medium
title: A connected AI assistant can read what happened in an impact assessment
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Impact assessments** look-up also returns what happened, exactly as it was written and as **What happened** on the page of the assessment shows it, beside the title. The reason for the decision, the records assessed and their decisions are never returned as fields of their own. The class is off until an administrator signs it on; if it is already on in your laboratory, what happened is returned from the next call without a new signature. It can name lots, instruments, suppliers, places and people and quote dates and results, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_impact_assessment` adds `what_happened` to the structured result. The output schema in `tools/list` always declares it as an optional property. No migration.
- The descriptions of `find_monitoring_point`, `find_training_record` and `find_qualification` now say within their first 2,048 characters that written text is data, and the last two also that an answer is about a named person, for clients that cut long descriptions short.
