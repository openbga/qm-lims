---
date: 2026-12-24
type: added
impact: medium
title: A connected AI assistant can read why an impact assessment was concluded or withdrawn
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Impact assessments** look-up also returns the reason signed when the assessment was concluded or withdrawn, exactly as it was written and as **Reason for the decision** on the page of the assessment shows it. An open assessment has none. The records assessed, the decision on each and the reason for it are never returned as fields of their own. The class is off until an administrator signs it on; if it is already on in your laboratory, the reason is returned from the next call without a new signature. It can name lots, instruments, suppliers, places and people and quote dates and results, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_impact_assessment` adds `decision_reason` to the structured result, null while the assessment is open. The output schema in `tools/list` always declares it as an optional property. No migration.
