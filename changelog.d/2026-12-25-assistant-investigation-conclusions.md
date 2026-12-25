---
date: 2026-12-25
type: added
impact: medium
title: A connected AI assistant can read how an investigation or out-of-trend evaluation was concluded
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Investigations**, **Excursion investigations** and **Out-of-trend evaluations** look-ups also return the signed **Outcome** and **Conclusion**, as the page of the record shows them, and for an out-of-specification investigation the **Assignable cause**. An open record has none. The nonconformance, the quality-system reference and the impact assessment are never returned with them. The class is off until an administrator signs it on; if it is already on in your laboratory, the conclusions are returned from the next call without a new signature. They can name lots, suppliers, places and people and quote results, and whoever runs the assistant then holds them, so check first that your laboratory may share them.

## Technical notes

- With the class `written_text` on, `find_investigation` adds `outcome`, `assignable_cause` and `conclusion` to the structured result, and `find_excursion_investigation` and `find_trend_evaluation` add `outcome` and `conclusion`. Each is null until the conclusion is signed, and `assignable_cause` also when none was written. The output schema in `tools/list` always declares them as optional properties. No migration.
