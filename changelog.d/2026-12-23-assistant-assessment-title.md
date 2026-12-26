---
date: 2026-12-23
type: added
impact: medium
title: A connected AI assistant can read the title of an impact assessment
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Impact assessments** look-up also returns the title of the assessment, exactly as it was written and as the heading of its page shows it. What happened and the reason for the decision are not returned with it. The class is off until an administrator signs it on; if it is already on in your laboratory, the title is returned from the next call without a new signature. A title can name the lot, supplier or place that failed, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_impact_assessment` adds `title` to the structured result. The output schema in `tools/list` always declares it as an optional property. No migration.
