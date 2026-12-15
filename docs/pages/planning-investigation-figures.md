---
title: Investigations in the figures
urls: planning:investigation_figures
views: planning.views.investigation_figures
templates: planning/quality_figure_records.html
models: analytical.Investigation, core.AuditEvent, core.ElectronicSignature, planning.Threshold
reviewed: 2026-12-14
summary: See which investigations concluded in the period or were waiting too long on its last day. Select an identifier to read the investigation.
---

## Common tasks

### Find conclusions

1. Set [[From]] and [[To]].
2. In [[Investigation]], choose [[All concluded]], [[Confirmed]] or [[Invalidated]].
3. Select [[Apply]].

### Check a long wait

1. Choose [[Open beyond the threshold]] and select [[Apply]].
2. Compare [[Opened]] with the last day of the period.
3. Select the investigation identifier to see what happened next.

## Good to know

- A case marked [[Still open]] may have closed since the period ended.
- If the lab had no threshold on the last day, the waiting list is empty.
- The demo labels synthetic scenario days. Each signature keeps its actual time.

## Purpose

Check the dates and outcomes behind the investigation counts in Lots and investigations.

## Who can use it

Signed-in reviewers, quality staff, auditors and administrators. Other roles receive 403.

## Layout

The dates and link to Lots and investigations sit above the filters. Each row shows one investigation, its outcome at the end of the period and the dates it opened and concluded. A message replaces the rows for empty or invalid filters.

## Actions

| Action | Result |
| --- | --- |
| Lots and investigations for this period | Opens the comparison using the same dates. Before the earliest comparison date the link opens the default period |
| Apply, Clear all | Apply the filters or return to all conclusions in the last 30 days |
| Investigation identifier | Open the investigation with its current status and history |
| Investigation, Opened, Concluded | Sort by identifier, opening day or conclusion day |
| Columns, Rows per page, pagination | Choose columns, page size or another page |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
| --- | --- | --- | --- | --- |
| From, To | — | Calendar dates | No | Inclusive period, at most 366 days |
| Investigation | `Investigation.outcome`, `Threshold.days` | Choice | No | All concluded, Confirmed, Invalidated or Open beyond the threshold |
| Investigation identifier | `Investigation.pk` | Identifier | — | Link to the investigation |
| At period end | `Investigation.outcome` | Status | — | Confirmed, Invalidated or Still open |
| Opened | `Investigation.opened_at` | Day | — | Opening day in the deployment time zone |
| Concluded | `ElectronicSignature.signed_at` | Day | — | Day of the conclusion signature, or Open at period end |

## Rules and hidden logic

- The list shows calendar dates in the laboratory’s time zone and date format. Filters and links keep YYYY-MM-DD.

- From alone covers up to 30 days, ending by today or covering one future day. To alone ends a 30-day period. Invalid filters show errors and no records.
- Conclusions count in the period of the signature even if the investigation opened earlier. Several failed tests in one investigation still give one conclusion.
- The waiting list uses the last threshold in force on To. An investigation must have been open for strictly more calendar days than that threshold. A case concluded that day is excluded. The waiting list makes no prediction for a future end date.
- The default order is latest conclusions first, then investigation ID. Open cases share the same reference day and sort by ID. Pages hold 25, 50 or 100 records.
- Demo scenario days can stand in for opening and conclusion dates. This page records no signatures or audit events.

## Related pages

- [Lots and investigations](/planning/figures/lots-and-investigations/)
- [Out-of-specification results](/planning/figures/oos-results/)
- Investigation record
