---
title: Out-of-specification results
urls: planning:oos_results
views: planning.views.oos_results
templates: planning/quality_figure_records.html
models: analytical.AnalyticalTest, analytical.Investigation, core.AuditEvent
reviewed: 2026-12-15
summary: See the submitted failures behind a count in Lots and investigations and the current outcome of each investigation.
---

## Common tasks

### Open a result

1. Find the test in the [[Test]] column.
2. Select the test identifier.

### Find failures with the same outcome

1. Choose a value in [[Investigation outcome]].
2. Select [[Apply]].

## Good to know

- The failed submission determines the date. A conclusion keeps the result in the same period.
- A test may be for a lot, a stability pull, a reassessment or additional testing. A failure in additional testing holds the comparison open.
- If a linked retest also failed, it appears on its own row with the outcome of the same investigation.
- A [[Synthetic scenario day]] is separate from the time the failing result was submitted.

## Purpose

Inspect the tests behind a failure count in Lots and investigations.

## Who can use it

Signed-in reviewers, quality staff, auditors and administrators. Other roles receive 403.

## Layout

The period, a link back to Lots and investigations and a note about what counts as a result appear above the filters. The list shows the test, its current investigation outcome, the submission day, the source lot and the kind of work. An empty period or invalid filter shows a message in place of the table.

## Actions

| Action | Result |
| --- | --- |
| Lots and investigations for this period | Opens the overview with the list's dates. For dates before the overview's allowed range, the link opens its default period |
| Apply, Clear all | Apply the filters or reset to all outcomes in the default period |
| Test identifier | Opens the test record |
| Test, Submission day | Sort the list |
| Columns, Rows per page, pagination | Choose visible columns, the page size or another page |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
| --- | --- | --- | --- | --- |
| From, To | — | Calendar dates | No | Inclusive period of failing submissions, at most 366 days |
| Investigation outcome | `Investigation.outcome` | Choice | No | All outcomes, Invalidated, Confirmed or Under investigation |
| Test | `AnalyticalTest.pk`, `AnalyticalTest.test_code` | Identifier and code | — | Test submitted as failing |
| Submission day | `AuditEvent.occurred_at` | Date | — | First failing submission in the deployment time zone, or a labelled synthetic scenario day |
| Lot | `Lot.number` | Identifier | — | Lot the tested material comes from |
| Work | `AnalyticalTest.lot`, `AnalyticalTest.pull`, `AnalyticalTest.reassessment` | Label | — | Lot, Stability pull, Reassessment or Additional testing |

## Rules and hidden logic

The period and submission dates use the laboratory's display format. Enter dates as YYYY-MM-DD. The list still sorts by the submission day when you select that column.

The default is the last 30 days through today. With only From, the period runs up to 30 days, capped at today unless From is in the future. With only To, the period ends on that day and covers 30 days. Invalid filters show errors and no records. The default order is newest submission day first, then test ID. The list offers 25, 50 or 100 records per page. Each test appears once and reflects the outcome now, including when it was a linked retest. Filtering changes no scientific evidence and requires no signature.

## Related pages

- [Investigations in the figures](/planning/figures/investigations/)
- [Lots and investigations](/planning/figures/lots-and-investigations/)
- Test record
