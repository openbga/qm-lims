---
date: 2026-12-31
type: added
impact: medium
title: A connected AI assistant can read which pulls of a stability study were missed and why
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Stability studies** look-up also lists the pulls recorded as missed, each with its storage condition, time point and **Missed reason**, as the page of the pull shows it. The reason is not signed. An overdue pull is not listed until someone records it as missed, so an empty list does not say that every pull was made. Who recorded it and when, and the other reasons of the pulls, are not returned. If the class is already on in your laboratory, the list is returned from the next call without a new signature. A reason can name lots, suppliers and people and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_stability_study` adds `missed_pulls` (a list of `condition`, `time_point` and `reason`) with `page` and `next_page` to the structured result. With the results class also on, both lists share the pages, at most 50 rows of each, and the longer one decides how many there are. The output schema in `tools/list` always declares `missed_pulls` as an optional property. No migration.
