---
date: 2027-01-02
type: added
impact: medium
title: A connected AI assistant can read why a method evidence record was withdrawn
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Method evidence** look-up also returns the reason a **Withdrawn** record was withdrawn, as **History** on its page shows it. Quality signed the reason if it had approved the record. The reason a draft was withdrawn is not signed, and the page of the record shows which it was. If the class is already on in your laboratory, the reason is returned from the next call without a new signature. It can name people and lots, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_method_evidence` adds `withdrawal_reason` to the structured result, null unless the state is Withdrawn. The output schema in `tools/list` always declares it as an optional property. No migration.
