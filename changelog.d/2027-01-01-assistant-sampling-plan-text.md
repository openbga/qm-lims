---
date: 2027-01-01
type: added
impact: medium
title: A connected AI assistant can read the instructions and rationale of the sampling plan version in force
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Sampling plans** look-up also returns the number of the approved version in force now with its **Instructions** and **Rationale**, as the plan page shows them. Nothing of a draft or another version is returned. A lot keeps the version its requirements were assigned with, which can be another one: its sampling page names it. If the class is already on in your laboratory, the texts are returned from the next call without a new signature. They can name people and suppliers and quote results, and whoever runs the assistant then holds them, so check first that your laboratory may share them.

## Technical notes

- With the class `written_text` on, `find_sampling_plan` adds `version_in_force`, `instructions` and `rationale` to the structured result, each null when no approved version is in force now. The output schema in `tools/list` always declares them as optional properties. No migration.
