---
title: Lots and investigations
urls: planning:quality_figures
views: planning.views.quality_figures
templates: planning/quality_figures.html
models: quality.Lot, quality.LotReceipt, core.ElectronicSignature, analytical.AnalyticalTest, analytical.Investigation, core.AuditEvent, planning.Threshold, laboratory.Equipment, laboratory.Calibration
reviewed: 2026-12-15
summary: Compare lot decisions, failing results, investigation waits and calibration deadlines across periods or by month. Select a count to open the records.
---

## Common tasks

### Compare two periods

1. Set [[From]] and [[To]].
2. Select [[Show figures]].
3. Compare the [[Selected period]] and [[Previous period]] columns.

### See which records were counted

1. Select a count in either period or under [[Monthly trends]].
2. Select the lot, test, investigation or equipment identifier to open its record.

### Read a monthly line

1. Choose the dates and select [[Show figures]].
2. Find a row under [[Monthly trends]].
3. Read the values beside the line. The first and last months include only the dates you selected.

## Good to know

- Both dates are included. The previous period ends the day before the selected one starts.
- A case that concludes today can change the breakdown for the period when the failing result was submitted.
- A case that closed later can still count as open at the end of an earlier period.
- An instrument taken out of service by its deadline counts toward [[Deadlines met]].
- Demo scenario days in the comparison are separate from the times the signatures were made.

## Purpose

See how many lots received a signed QC decision and how long they took. Compare failing results with signed conclusions, investigate long waits and check calibration deadlines.

## Who can use it

Signed-in reviewers, quality staff, auditors and administrators. Other roles receive 403 and do not see the Planning tab for this page. All links to the figure records require the same roles.

## Layout

The Planning tabs and today's date sit above the period comparison. The heading of each comparison column shows the first and last day of the period. Invalid dates show **The figures cannot be shown** in place of the table. A note explains which results contribute to the invalidated share and that investigation outcomes can change. Another note appears when either period or any displayed month uses a demo scenario day. Monthly trends shows the same figures for the selected period with a line next to each row of values. Each monthly column names the month and the days included.

## Actions

| Action | Result |
| --- | --- |
| Show figures | Applies the date range in the address and loads both periods |
| Clear all | Returns to the last 30 days. Appears for a changed or invalid period |
| A count in either table | Opens the matching lots, results, investigations or deadlines for those days, including a link for a zero count |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
| --- | --- | --- | --- | --- |
| From, To | — | Calendar dates | No | Inclusive bounds in the deployment time zone |
| Lots decided, Released, Rejected | `ElectronicSignature.signed_at`, `Lot.state` | Lots | — | Lots with a signed release or rejection in the period |
| Released share | — | Percent | — | Released divided by the total releases and rejections |
| Median lot QC time | `LotReceipt.received_on`, `Lot.created_at`, `ElectronicSignature.signed_at` | Days | — | Middle elapsed time from receipt to signed decision. For an even count, the mean of the middle two |
| 9 in 10 lots decided within | Same as median | Days | — | Fewest elapsed days that at least 90% of the decided lots did not exceed |
| Out-of-specification results | `AuditEvent.occurred_at`, `AuditEvent.after` | Tests | — | Tests first submitted as failing in the period |
| Invalidated, Confirmed, Under investigation | `Investigation.outcome` | Tests | — | The outcome of the associated investigation at the time of reading |
| Invalidated share of concluded results | — | Percent | — | Invalidated results divided by the total invalidated and confirmed results |
| Investigations concluded, Confirmed at conclusion, Invalidated at conclusion | `ElectronicSignature.signed_at`, `Investigation.outcome` | Cases | — | Signed conclusions in the period, counted once per investigation |
| Median time to conclusion, 9 in 10 investigations concluded within | `Investigation.opened_at`, `ElectronicSignature.signed_at` | Days | — | Same calculations as lot QC time, from opening to signed conclusion |
| Open beyond the threshold at period end | `Threshold.days`, `Investigation.opened_at` | Cases | — | Cases open longer than the threshold in force on the last day |
| Calibration deadlines, Deadlines met, Deadlines missed | `Calibration.due_date`, `Calibration.performed_at`, `Calibration.accepted_at`, `AuditEvent.occurred_at` | Deadlines | — | Accepted passing calibrations covering time in service whose last valid day fell in the period through today. |
| Share of deadlines met | — | Percent | — | Deadlines met divided by all deadlines in the period |

## Rules and hidden logic

- The period headings, counts and QC times use the laboratory's display formats. A median of 2.5 days may read 2,5. Enter dates as YYYY-MM-DD.
- The default is 30 days through today. From alone starts up to 30 days ending no later than today, or a single future day. To alone ends a 30-day period. The limit is 366 days. A period with its end before its start or above the limit shows a field error.
- The original lot decision counts once. Cancellations, reassessments and additional testing conclusions are excluded. QC time uses the current receipt date, or the local creation day for a lot without a receipt.
- A submitted failure counts once per test, including failures of stability pulls, reassessments, additional testing and linked retests. A test that never had a failing submission is excluded. The investigation opened by the failure or associated with a retest supplies its current outcome.
- A case that closed on the period's last day is no longer open that day. Without a threshold the page shows **No threshold**. A future end date shows **Period not ended** for waits.
- Equipment meets a deadline by passing again or leaving service by the last valid day, inclusive. A later pass counts by its performance date once accepted. When two passes have the same performance time, the one with the higher calibration ID counts as later. A failure can remove equipment from service.
- A pass performed during maintenance must still be valid and current when accepted or, if the equipment is still out of service, when it next returns. A removal before the pass took effect cannot meet its deadline.
- Percentages round half up to whole percent. An em dash and a gap in the line mean no value. Lines range from zero to the highest value for that row, or to 100% for a share. The table gives the exact values.
- The demo seed records synthetic scenario days separately. The figures use these days for the marked decisions, failures, investigation dates and threshold changes. The source records retain their actual signature and submission timestamps.
- The page reads evidence without making transitions, taking signatures or writing audit events.

## Related pages

- [Decided lots](/planning/figures/lots/)
- [Out-of-specification results](/planning/figures/oos-results/)
- [Investigations in the figures](/planning/figures/investigations/)
- [Calibration deadlines](/planning/figures/calibrations/)
- [Figures](/planning/figures/)
