---
date: 2026-12-14
type: added
impact: medium
title: Choose how dates and numbers appear in Planning
area: Planning
link: planning:work_list
---
The laboratory can choose dates with a named month and numbers with a decimal point or comma in the **Planning** figures, their records and the work tables. Printed figures keep all ten breakdown columns and phones show each due date above its status. Date entry and CSV files keep their existing formats.

## Technical notes

- Set `DISPLAY_DATE_FORMAT` to `iso` (default), `day-month-year` or `month-day-year`. Set `DISPLAY_NUMBER_FORMAT` to `plain` (default), `grouped-point` or `grouped-comma`. See `docs/operations.md` for examples.
- `manage.py check` reports invalid choices. The display settings leave the time zone, signed records, calculations and input parsing unchanged. No migration.
