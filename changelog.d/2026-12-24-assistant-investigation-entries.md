---
date: 2026-12-24
type: added
impact: medium
title: A connected AI assistant can read the entries of an out-of-specification investigation
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Investigations** look-up also returns the entries of the investigation, oldest first, each with its kind (such as Laboratory assessment, Evidence or Authorized retest or resample) and its text, exactly as it was written and as **Investigation record** on the investigation page shows it. The trigger, conclusion and reference fields, and the author and time of an entry, are never returned as fields of their own. The class is off until an administrator signs it on; if it is already on in your laboratory, the entries are returned from the next call without a new signature. Entries can name lots, suppliers and people and quote results, and whoever runs the assistant then holds them, so check first that your laboratory may share them.

## Technical notes

- With the class `written_text` on, `find_investigation` adds `entries` (each with `kind` and `text`, at most 50 on a page), `page` and `next_page` to the structured result, and takes an optional `page`. The output schema in `tools/list` always declares them as optional properties. No migration.
