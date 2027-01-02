---
date: 2027-01-02
type: added
impact: medium
title: A connected AI assistant can read the characteristics evaluated in a method evidence record
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Method evidence** look-up also returns the **Characteristics evaluated** table of the record: each characteristic with its **Acceptance criterion**, **Result obtained** and whether the criterion was **Met** or **Not met**. If the class is already on in your laboratory, they are returned from the next call without a new signature. They quote results of the study, and whoever runs the assistant then holds them, so check first that your laboratory may share them.

## Technical notes

- With the class `written_text` on, `find_method_evidence` adds `characteristics` to the structured result: a list of at most 30 objects with `characteristic`, `acceptance_criterion`, `result_obtained` and `criterion`, in the order of the page, empty when the record lists none. The output schema in `tools/list` always declares it as an optional property. No migration.
