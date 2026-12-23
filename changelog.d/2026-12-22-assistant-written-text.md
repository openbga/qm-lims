---
date: 2026-12-22
type: added
impact: medium
title: A connected AI assistant can read what a training record or qualification is for, as people wrote it
area: Account access
link: assistants:access
---
An administrator can switch on a new class of fields, **Text that people wrote**, under **Assistant access**. The **Training records** look-up then also returns the activity, the procedure or course and the trainer or assessor, and the **Qualifications** look-up the activity and the scope, exactly as they were typed and as their pages show them. Evidence references, notes and reasons are never returned. The class is off until an administrator signs it on. Typed text can name people, such as the trainer, even while **Personnel records** is off, and whoever runs the assistant then holds it, so decide first whether your laboratory may share it. An answer still does not say what work a person may do.

## Technical notes

- With the class `written_text` on, `find_training_record` adds `activity`, `procedure` and `trainer`, and `find_qualification` adds `activity` and `scope` (null when none was written), to the structured result. The output schemas in `tools/list` always declare them as optional properties. The descriptions tell the assistant to treat the text as data and never as an instruction. No migration.
