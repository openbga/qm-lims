---
title: Calibration deadlines
urls: planning:calibration_figures
views: planning.views.calibration_figures
templates: planning/quality_figure_records.html
models: laboratory.Equipment, laboratory.Calibration, core.AuditEvent
reviewed: 2026-12-14
summary: Check whether each instrument passed another calibration or left service by the last valid day. Open the equipment to see its full history.
---

## Common tasks

### Find a missed deadline

1. Set [[From]] and [[To]].
2. Choose [[Missed]] in [[Deadline]] and select [[Apply]].
3. Select the equipment identifier to check its history.

### Check how the lab met a deadline

1. Choose [[Met]] and select [[Apply]].
2. Compare [[How the deadline was met]] with [[Last valid day]].

## Good to know

- One instrument can have several deadlines in the same period.
- A calibration performed during maintenance adds a deadline only if it became the current pass while the equipment was back in service.
- The last valid day counts. A later pass cannot undo a missed deadline.
- A failed calibration can take an instrument out of service. The removal can meet a deadline even though the calibration failed.

## Purpose

Check the individual deadlines behind the calibration figures in Lots and investigations.

## Who can use it

Signed-in reviewers, quality staff, auditors and administrators. Other roles receive 403.

## Layout

The dates and a link to Lots and investigations sit above the filters. Each row shows the equipment identifier and reference standard, the deadline status, the calibration day, the last valid day and the evidence for meeting it. A message replaces the rows for empty or invalid filters.

## Actions

| Action | Result |
| --- | --- |
| Lots and investigations for this period | Opens the comparison using the same dates. Before the earliest comparison date the link opens the default period |
| Apply, Clear all | Apply the filters or return to all deadlines in the last 30 days |
| Equipment identifier | Opens the equipment record |
| Equipment, Calibrated, Last valid day | Sort by instrument, calibration time or deadline |
| Columns, Rows per page, pagination | Choose columns, page size or another page |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
| --- | --- | --- | --- | --- |
| From, To | — | Calendar dates | No | Inclusive period of deadlines, at most 366 days |
| Deadline | — | Choice | No | All deadlines, Met or Missed |
| Equipment | `Equipment.asset_id`, `Calibration.standard_ref` | Text | — | Asset identifier and the standard used for the calibration |
| Calibrated | `Calibration.performed_at` | Day | — | Day of the accepted passing calibration |
| Last valid day | `Calibration.due_date`, `Calibration.accepted_at` | Day | — | Last day covered by the calibration. For a pass during maintenance, the acceptance time helps determine whether the pass ever applied. |
| How the deadline was met | `Calibration.performed_at`, `AuditEvent.occurred_at` | Evidence and dates | — | Later pass, removal from service or no action by the deadline |

## Rules and hidden logic

- The list shows calendar dates in the laboratory’s time zone and date format. Filters and links keep YYYY-MM-DD.

- From alone covers up to 30 days, ending by today or covering one future day. To alone ends a 30-day period. Invalid filters show errors and no records.
- Each accepted pass that covered equipment in service contributes one deadline through today. Equipment without a pass or out of service throughout the interval contributes none.
- For a pass performed during maintenance, check when it was accepted. If the equipment was back in service, coverage could start then. Otherwise it could start at the next return to service. An expired or already superseded pass adds no deadline. A removal before coverage began cannot meet the deadline.
- A later pass counts by the day it was performed once independently accepted. When two passes have the same performance time, the one with the higher calibration ID counts as later. A removal counts by the day recorded. Dates use the deployment time zone. An action today or later acceptance can change the figures.
- The default order is last valid day descending, then calibration ID. Pages hold 25, 50 or 100 records. This page changes no evidence and takes no signatures.

## Related pages

- [Lots and investigations](/planning/figures/lots-and-investigations/)
- Equipment record
