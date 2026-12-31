---
date: 2026-12-30
type: added
impact: medium
title: A connected AI assistant can read why a sample preparation was corrected
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Preparations** look-up also returns the record that corrects a sample preparation, with its identifier, its staff page and the **Reason** that page shows. It is returned when the assistant asks for the preparation that was corrected, whose status is Superseded, and is the record under **Corrected by** on the preparation page. That correction can have been corrected again or withdrawn since, so the assistant has to look it up too before it says what stands. A **Current** record can be a correction itself: the answer does not say so, and its page names the earlier record under **Corrects**. If the class is already on in your laboratory, the reason is returned from the next call without a new signature. It can name people, lots and suppliers and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_preparation` adds `corrected_by` (an object with `identifier`, `reason` and `url`) to the structured result. It is null when no correction followed the record asked for. The output schema in `tools/list` always declares it as an optional property. No migration.
