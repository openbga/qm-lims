---
title: Manufacturing batches
urls: manufacturing:list
views: manufacturing.views.batch_list
templates: manufacturing/list.html
models: manufacturing.Batch, manufacturing.Link, quality.Lot
reviewed: 2026-12-14
summary: Find which batches and shipments used a material lot, or follow a shipment back to its batches and their material lots.
---

## Common tasks

### Trace a shipment back to its materials

1. Enter the complete [[Shipment number]]. If two systems use that number, enter the [[Source system]] too.
2. Select [[Apply]].
3. Open each batch number and check [[Material lots]] against the source documents.

### Find shipments that used a lot

1. Enter the complete lot number in [[Material lot]] and select [[Apply]].
2. Open each batch and check [[Shipments]].
3. Select a shipment number to see every linked batch from the same system.

### Find a batch with only part of its number

1. Select [[Clear all]] if another filter is active.
2. Type the part you know in [[Find a batch]] and select [[Apply]].
3. Check the source system before opening the batch.

## Good to know

- [[Find a batch]] matches part of a number or system name. The other filters match the entire value, including capital letters.
- Counts show all current links of a matching batch, even when you searched for just one lot.
- Withdrawn links stay in the batch history. Look up the batch number to find them.
- An empty list means there are no matching links on file. Check the manufacturer's records for gaps.

## Purpose

Trace materials through the batches and shipments recorded by quality. The list describes the manufacturer's records and makes no QC decision.

## Who can use it

- Sign-in required. Analysts, reviewers, quality, admins and auditors can read the list. A signed-in account without a laboratory role receives 403.
- Only quality sees **New manufacturing batch** or can open its form.

## Layout

- The header links to **Material lots** and, for quality, **New manufacturing batch**.
- The search and three filters sit above the table of batches, systems, link counts and last change. The footer offers paging and column settings.
- Empty states are "No manufacturing batches yet", "No manufacturing batches match these filters" and "These filters cannot be applied".

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Material lots** | Always | Any viewer | Opens the lot list |
| **New manufacturing batch** | Header and empty register | Quality | Opens the batch and first material form |
| **Apply** | Always | Any viewer | Applies all filters from page one |
| **Clear all** or **Clear filters** | Active search or filters, or empty filtered results | Any viewer | Returns to the unfiltered list |
| Batch number | Each row | Any viewer | Opens the batch and its link history |
| **Batch**, **Source system**, **Last change** headings | Table visible | Any viewer | Sorts by that column, reversing the direction on the next selection |
| **Columns** | Results | Any viewer | Saves visible columns and their order for your account. Batch stays visible |
| **Rows per page**, **Show** and page buttons | Results, with directions available on multiple pages | Any viewer | Changes page size or moves through results |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Find a batch (`q`) | — | Text | No | Part of the batch, source system, lot or shipment, ignoring case |
| Material lot (`lot`) | `Lot.number` | Text, max 80 | No | Complete internal lot number |
| Shipment number (`shipment`) | `Link.shipment` | Text, max 120 | No | Complete outgoing shipment number |
| Source system (`system`) | `Batch.system` | Text, max 80 | No | Exact system name |
| Batch | `Batch.number` | Text, max 120 | — | Number in the source system |
| Source system | `Batch.system` | Text, max 80 | — | System that identifies the batch |
| Material lots, Shipments | `Link.lot`, `Link.shipment` | Counts | — | Current links of each kind |
| Last change | `Link.recorded_at` | Date and time | — | Latest entry, correction or withdrawal |
| Sort (`sort`, hidden) | — | Choice | No | Current table order |
| Rows per page (`per_page`) and page (`page`) | — | Numbers | No | 25, 50 or 100 rows per page and the requested page |

## Rules and hidden logic

- Filters combine on the same batch. The exact filters respect case. Outer spaces are ignored. Invalid filters show no rows until corrected or cleared.
- A lot or shipment matches only while its link is current. A batch whose links have all been withdrawn remains searchable by batch number and system.
- Default and unknown orders show the last change first. Ties use the batch ID. Number ties use the system and system ties use the number. The last change column can hide on a narrow screen.
- The default page size is 25. An invalid page size uses 25, a nonnumeric page shows page one and an out-of-range page shows the last page.
- Viewing and filtering create no signature or manufacturing audit event.

## Related pages

- [Material lots](/lots/)
- [New manufacturing batch](/manufacturing/new/)
- Manufacturing batch and lot records
