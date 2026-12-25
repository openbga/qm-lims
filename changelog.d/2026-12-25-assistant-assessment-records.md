---
date: 2026-12-25
type: added
impact: medium
title: A connected AI assistant can read the decision on each record of an impact assessment
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Impact assessments** look-up also returns the tests, lots, stability studies and certificates of the assessment, each with the **Decision**, the reason for it and, for an affected record, what is done about it, as the page of the assessment shows them. A record without a decision says so, and decisions can change until the assessment is concluded. Why a record is in the assessment, the follow-up reference, the hold, and who decided and when are not returned. The class is off until an administrator signs it on; if it is already on in your laboratory, the records are returned from the next call without a new signature. They can name lots, suppliers and people and quote results, and whoever runs the assistant then holds them, so check first that your laboratory may share them.

## Technical notes

- With the class `written_text` on, `find_impact_assessment` adds `records` (`kind`, `identifier`, `decision`, `reason`, `follow_up`), `page` and `next_page` to the structured result, in pages of at most 50, and takes an optional `page` argument. The output schema in `tools/list` always declares them as optional properties. No migration.
