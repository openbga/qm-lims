---
date: 2026-12-22
type: added
impact: medium
title: A connected AI assistant can read who a training record or qualification is about with the personnel records class
area: Account access
link: assistants:access
---
An administrator can switch on a new class of fields, **Personnel records**, under **Assistant access**. The **Training records** look-up then also returns the trainee, the outcome (such as **Not yet competent**) and the day the training was completed, and the **Qualifications** look-up the person or instrument qualified and the first and last day it is valid, as their pages show them. The activity or method, procedure, trainer, scope and evidence do not come with this class, so an answer does not say what work a person may do. The class is off until an administrator signs it on. Whoever runs the assistant then holds this information about named people, so decide first whether your laboratory may share it.

## Technical notes

- With the class `personnel_records` on, `find_training_record` adds `trainee`, `outcome` and `completed_on`, and `find_qualification` adds `subject`, `valid_from` and `valid_until`, to the structured result. Dates are `YYYY-MM-DD`. The output schemas in `tools/list` always declare them as optional properties. No migration.
