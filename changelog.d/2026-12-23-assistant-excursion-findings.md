---
date: 2026-12-23
type: added
impact: medium
title: A connected AI assistant can read the findings of an excursion investigation
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Excursion investigations** look-up also returns the laboratory and sampling check, the microorganisms identified, the cause, the products and lots affected and the actions, exactly as they were written and as the investigation page shows them. The outcome, the conclusion and the references are never returned. The class is off until an administrator signs it on; if it is already on in your laboratory, the findings are returned from the next call without a new signature. Findings can name lots, places and people and quote results, and whoever runs the assistant then holds them, so check first that your laboratory may share them. While an investigation is open its findings are not signed and can still change.

## Technical notes

- With the class `written_text` on, `find_excursion_investigation` adds `laboratory_check`, `identification`, `cause`, `effect` and `actions` to the structured result, each null where nothing is written. The output schema in `tools/list` always declares them as optional properties. No migration.
