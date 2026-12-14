---
date: 2026-12-14
type: changed
impact: medium
title: Read dates and counts consistently across dashboards and reminders
area: Dashboards and Planning
link: quality:flow
---
The laboratory’s date and number formats now carry through from dashboards and **Reminders** to the lists and records they open, including **Material lots** and **Sampling schedules**. You’ll also see them in **Product review**, page headings, list footers, stock confirmations and **What’s new**. On phones, the Quality comparison uses narrower gaps between columns and reminder details use the full width of their column.

## Technical notes

- The existing `DISPLAY_DATE_FORMAT` and `DISPLAY_NUMBER_FORMAT` settings apply. Defaults remain ISO dates and ungrouped numbers with a decimal point. See `docs/operations.md`.
- The number setting covers audit and queue totals, open actions on periodic reviews, contract approvals and linked records on supplier qualifications and certificates. The date setting also applies to lot and method summaries and supplier certificate issue dates.
- **Product review** and **Export review data** show period dates and counts in the same formats. Reported values and statistics keep their original formatting.
- Entry formats, identifiers, timestamps, signed evidence and exports stay unchanged. There is no migration.
