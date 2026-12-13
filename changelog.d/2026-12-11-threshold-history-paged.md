---
date: 2026-12-11
type: changed
impact: low
title: The threshold history on Targets and thresholds is paged
area: Planning
link: planning:targets
pr: 143
---
On **Targets and thresholds**, **Threshold changes** now shows 25 changes per page by default, with its own **Rows per page**, **Columns** and page buttons, as **Target changes** does. Paging one history leaves the other on the page it shows.

## Technical notes

- The threshold history pages on `thresholds-page` and `thresholds-per_page`; the target history keeps `page` and `per_page`. `core.grids.paginate(..., prefix=...)` gives a second list on a page parameters of its own, and the shared pager keeps every other parameter.
