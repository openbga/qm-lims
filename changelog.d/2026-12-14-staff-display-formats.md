---
date: 2026-12-14
type: changed
impact: medium
title: Read dates and counts consistently across dashboards and reminders
area: Dashboards and Planning
link: quality:flow
---
The laboratory’s date and number formats now carry through from dashboards and **Reminders** to the lists and records they open, including **Material lots** and **Sampling schedules**. They also apply to **Product review**, page headings, list footers, stock confirmations, **What’s new** and dates on the **Materials**, **Methods**, **Suppliers** and **Rule sets** lists. On phones, the Quality comparison uses narrower gaps between columns, reminder details use the full column width and **Methods** keeps each date together below its label when space runs short.

## Technical notes

- The existing `DISPLAY_DATE_FORMAT` and `DISPLAY_NUMBER_FORMAT` settings apply. Defaults remain ISO dates and ungrouped numbers with a decimal point. See `docs/operations.md`.
- The number setting covers audit and queue totals, open actions on periodic reviews, contract approvals and linked records on supplier qualifications and certificates. The date setting also applies to lot and method summaries and supplier certificate issue dates.
- **Product review** and **Export review data** show period dates and counts in the same formats. Reported values and statistics keep their original formatting.
- Account setup dates use the same local calendar. Last use keeps its time and zone.
- The lists show the local day of creation, review or an effective boundary. Proficiency testing deadlines keep the date on the participation.
- Entry formats, identifiers, timestamps, signed evidence and exports stay unchanged. There is no migration.
