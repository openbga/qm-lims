---
date: 2026-12-14
type: changed
impact: medium
title: Read dates and counts consistently across dashboards and reminders
area: Dashboards and Planning
link: quality:flow
---
The laboratory’s chosen formats now apply to dashboard dates, counts and figures, **Material lots** dates and **Reminders**. The date above a page title and the counts below a list use those formats too. The Quality comparison uses less space between columns on a phone. Reminder details use the full width of their column.

## Technical notes

- The existing `DISPLAY_DATE_FORMAT` and `DISPLAY_NUMBER_FORMAT` settings apply. Defaults remain ISO dates and ungrouped numbers with a decimal point. See `docs/operations.md`.
- Entry formats, identifiers, timestamps, signed evidence and exports stay unchanged. There is no migration.
