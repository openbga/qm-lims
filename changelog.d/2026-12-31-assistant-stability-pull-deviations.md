---
date: 2026-12-31
type: added
impact: medium
title: A connected AI assistant can read the deviations recorded with the pulls of a stability study
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Stability studies** look-up also lists the pulls recorded with a deviation, each with its storage condition, time point and **Deviation**, as the page of the pull shows it. A pull outside its window needs a deviation, and one can be written for a pull inside it. The deviation is not signed when it is written. A reviewer who accepts the pull signs the record that holds it, and the answer does not say whether one did. The window of the pull, who made it and when, and the other reasons of the pulls are not returned. If the class is already on in your laboratory, the list is returned from the next call without a new signature. A deviation can name lots, suppliers and people and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_stability_study` adds `pull_deviations` (a list of `condition`, `time_point` and `deviation`) to the structured result. It shares `page` and `next_page` with `missed_pulls` and, with the results class also on, `results`: at most 50 rows of each, and the longest list decides how many pages there are. A pull made and then recorded as missed is in both lists. The output schema in `tools/list` always declares `pull_deviations` as an optional property. No migration.
