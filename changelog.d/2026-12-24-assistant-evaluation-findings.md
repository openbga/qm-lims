---
date: 2026-12-24
type: added
impact: medium
title: A connected AI assistant can read the findings of an out-of-trend evaluation
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Out-of-trend evaluations** look-up also returns the laboratory check, the cause, the lots and results affected and the actions, exactly as they were written and as the evaluation page shows them. The outcome, conclusion and reference fields are never returned. The class is off until an administrator signs it on; if it is already on in your laboratory, the findings are returned from the next call without a new signature. Findings can name lots, suppliers and people and quote results, and whoever runs the assistant then holds them, so check first that your laboratory may share them. While an evaluation is open its findings are not signed and can still change.

## Technical notes

- With the class `written_text` on, `find_trend_evaluation` adds `laboratory_check`, `cause`, `effect` and `actions` to the structured result, each null where nothing is written. The output schema in `tools/list` always declares them as optional properties. No migration.
