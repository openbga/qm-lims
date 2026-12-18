---
title: Decided lots
urls: planning:decided_lots
views: planning.views.decided_lots
templates: planning/quality_figure_records.html
models: quality.Lot, quality.LotReceipt, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-14
summary: See the releases and rejections behind a lot count, with the dates and elapsed time used for lot QC time.
---

## Common tasks

### Open a lot's decision

1. Find the lot by its identifier in the [[Lot]] column.
2. Select the identifier to open its record.

### Show just one decision

1. Choose [[Released]] or [[Rejected]] in [[Decision]].
2. Select [[Apply]].

## Good to know

- Only signed releases and rejections appear here.
- [[Creation day used]] means the lot has no receipt record.
- A [[Synthetic scenario day]] is the day assigned to a demo decision. The record keeps its actual signature time.

## Purpose

Inspect the records behind a lot count in Lots and investigations.

## Who can use it

Signed-in reviewers, quality staff, auditors and administrators. Other roles receive 403.

## Layout

The period and a link back to Lots and investigations appear above the filters. The list shows the lot identifier, decision, decision day, receipt day and QC time. An empty period or invalid filter shows a message in place of the table.

## Actions

| Action | Result |
| --- | --- |
| Lots and investigations for this period | Opens the overview with the list's dates. For dates before the overview's allowed range, the link opens its default period |
| Apply, Clear all | Apply the filters or reset to all decisions in the default period |
| Lot identifier | Opens the material lot record |
| Lot, Decision day, QC time (days) | Sort the list |
| Columns, Rows per page, pagination | Choose visible columns, the page size or another page |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
| --- | --- | --- | --- | --- |
| From, To | — | Calendar dates | No | Inclusive decision period, at most 366 days |
| Decision | `Lot.state` | Choice | No | All decisions, Released or Rejected |
| Lot | `Lot.number` | Identifier | — | Lot behind the decision |
| Decision day | `ElectronicSignature.signed_at` | Date | — | Signed release or rejection in the deployment time zone, or a labelled synthetic scenario day |
| Receipt day | `LotReceipt.received_on` | Date | — | Current receipt date. Shows Creation day used when there is no receipt |
| QC time (days) | — | Calendar days | — | Decision day minus receipt or creation day |

## Rules and hidden logic

The period, decision and receipt dates and QC time use the laboratory's display formats. Enter dates as YYYY-MM-DD. Sorting uses the underlying dates or number of days.

The default is the last 30 days through today. With only From, the period runs up to 30 days, capped at today unless From is in the future. With only To, the period ends on that day and covers 30 days. Invalid filters show errors and no records. The default order is newest decision day first, then lot ID. The list offers 25, 50 or 100 records per page. Each lot appears once. Filtering changes no scientific evidence and requires no signature.

## Related pages

- [Investigations in the figures](/planning/figures/investigations/)
- [Lots and investigations](/planning/figures/lots-and-investigations/)
- Material lot record
