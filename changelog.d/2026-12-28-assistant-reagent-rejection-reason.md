---
date: 2026-12-28
type: added
impact: medium
title: A connected AI assistant can read why a reagent, standard or solution lot was rejected
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Reagents and standards** look-up also returns the reason a lot was rejected, as **History** on the lot page shows it. A lot that is not rejected has none. A solution prepared from a rejected lot cannot be used either, but has none unless it was rejected itself. Who rejected the lot and when and the reasons of its other steps are not returned. The class is off until an administrator signs it on; if it is already on in your laboratory, the reason is returned from the next call without a new signature. It can name people, suppliers and lots and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_reagent_lot` adds `rejection_reason` to the structured result. It is null unless the state is Rejected. The output schema in `tools/list` always declares it as an optional property. No migration.
