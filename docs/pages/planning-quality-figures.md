---
title: Lots and investigations
urls: planning:quality_figures
views: planning.views.quality_figures
templates: planning/quality_figures.html
models: quality.Lot, quality.LotReceipt, core.ElectronicSignature, analytical.AnalyticalTest, analytical.Investigation, core.AuditEvent
reviewed: 2026-12-14
summary: Compare signed lot decisions, lot QC time and submitted out-of-specification results for two equal periods. Select a count to see the records behind it.
---

## Common tasks

### Compare two periods

1. Set [[From]] and [[To]].
2. Select [[Show figures]].
3. Compare the [[Selected period]] and [[Previous period]] columns.

### See which records were counted

1. Select a number in either period.
2. Select a lot or test identifier to open its record.

## Good to know

- Both dates are included. The previous period ends the day before the selected one starts.
- Lot QC time uses calendar days. A lot received and decided on the same day took zero days.
- A case that concludes today can change the breakdown for the period when the failing result was submitted.
- If an original test and its linked retest both failed, each contributes a result.
- Demo scenario days in the comparison are separate from the times the signatures were made.

## Purpose

See how many lots received a signed QC decision and how long they took. Compare the current investigation outcomes of failures submitted in each period.

## Who can use it

Signed-in reviewers, quality staff, auditors and administrators. Other roles receive 403 and do not see the Planning tab for this page. All links to the figure records require the same roles.

## Layout

The Planning tabs and today's date sit above the period comparison. The heading of each comparison column shows the first and last day of the period. Invalid dates show **The figures cannot be shown** in place of the table. A note explains which results contribute to the invalidated share and that investigation outcomes can change. Another note appears when either period contains demo scenario days.

## Actions

| Action | Result |
| --- | --- |
| Show figures | Applies the date range in the address and loads both periods |
| Clear all | Returns to the last 30 days. Appears for a changed or invalid period |
| A count in either column | Opens the matching Decided lots or Out-of-specification results list for that period, including a link for a zero count |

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

## Rules and hidden logic

- The period headings, counts and QC times use the laboratory's display formats. A median of 2.5 days may read 2,5. Enter dates as YYYY-MM-DD.
- The default is 30 days through today. From alone starts up to 30 days ending no later than today, or a single future day. To alone ends a 30-day period. The limit is 366 days. A period with its end before its start or above the limit shows a field error.
- The original lot decision counts once. Cancellations and reassessment decisions are excluded. QC time uses the current receipt date, or the local creation day for a lot without a receipt.
- A submitted failure counts once per test, including failures of stability pulls, reassessments and linked retests. A test that never had a failing submission is excluded. The investigation opened by the failure or associated with a retest supplies its current outcome.
- Percentages round half up to whole percent. An em dash shows when a percentage has no denominator or no lot contributes to a time statistic.
- The demo seed records synthetic scenario days separately. The figures use these days for the marked lot decisions and failures. The source records retain their actual signature and submission timestamps.
- The page reads evidence without making transitions, taking signatures or writing audit events.

## Related pages

- [Decided lots](/planning/figures/lots/)
- [Out-of-specification results](/planning/figures/oos-results/)
- [Figures](/planning/figures/)
