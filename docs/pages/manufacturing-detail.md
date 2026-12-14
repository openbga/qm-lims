---
title: Manufacturing batch
urls: manufacturing:detail
views: manufacturing.views.detail
templates: manufacturing/detail.html, manufacturing/links.html
models: manufacturing.Batch, manufacturing.Link, quality.Lot, core.UserPreference
reviewed: 2026-12-14
summary: Check which lots went into this batch and which shipments included it. Each link names its source document. The history shows who recorded, corrected or withdrew it and why.
---

## Common tasks

### Check the materials in a shipment

1. Check [[Source system]] and [[Batch number]] against the manufacturer's record.
2. Find the shipment under [[Shipments]] and check its document and version.
3. Under [[Material lots]], select each lot number to open its record.

### Find other batches in the same shipment

1. Under [[Shipments]], select the shipment number.
2. Open each matching batch in the same source system.

### Choose the columns you see

1. Select [[Columns]] below [[Material lots]] or [[Shipments]].
2. Select the columns you need and use the arrows to move them.
3. Select [[Done]] to return to the [[Columns]] button for this table. You can then open [[Columns]] on the other table. Your account remembers both layouts across batches.

### Correct a link with the quality role

1. Find the current row under [[Material lots]] or [[Shipments]].
2. If only the document or its version is wrong, select [[Correct reference]].
3. For a wrong lot, shipment or batch, select [[Withdraw link]] and record the right link on the right batch.
4. Check [[Link history]] for the reason and the earlier entry.

## Good to know

- The links describe what the manufacturer recorded. They do not authorize use of a lot or shipment of a batch.
- [[QC status]] shows the lot's current state. Open the lot to check holds, dates and the signed decision.
- A shipment can contain several batches and a batch can go out in several shipments.
- A current material link prevents cancellation of the lot as received in error. Correcting the document reference keeps the link current.
- A missing link can mean the source record still needs to be entered. Check the manufacturer's records before drawing a conclusion.

## Purpose

Show how the materials of this batch relate to its outgoing shipments, with a history of the supporting references.

## Who can use it

- Analysts, reviewers, quality, admins and auditors can view after signing in. Other signed-in accounts receive 403.
- Only quality sees the actions to record, correct or withdraw a link. Direct requests for these actions without quality receive 403.

## Layout

- The header shows the batch number, source system, revision and whether materials and shipments are linked. **Manufacturing batch** gives the original recorder and time.
- **Material lots** lists current materials and their QC status. **Shipments** lists current outgoing shipment numbers. Both show evidence and attribution. Empty tables show "No material lots linked" or "No shipments linked".
- **Link history** shows every entry, including earlier references and withdrawals.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Lots** or **Manufacturing batches** | Breadcrumbs | Any viewer | Opens the corresponding list |
| **Record material use** or **Record shipment** | Header | Quality | Opens a form to add a lot or shipment |
| Material lot number | Each material | Any viewer | Opens the lot record |
| Shipment number | Each shipment | Any viewer | Lists batches with the exact shipment and system |
| **Correct reference** | Each current link | Quality | Opens the correction form for the document and version |
| **Withdraw link** | Each current link | Quality | Opens the withdrawal form |
| **Columns** | Below a table with links | Any viewer | Choose which columns to show and their order. Changes save immediately |
| **Reset columns** or **Done** | Columns dialog | Any viewer | Restore the defaults for that table or close the dialog |
| **Rows per page**, **Show** and page buttons | Tables with rows, and history with several pages | Any viewer | Changes page size or moves through one section |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Batch number and Source system | `Batch.number`, `Batch.system` | Text | — | Together identify this batch |
| Recorded | `Batch.recorded_by`, `Batch.recorded_at` | User, date and time | — | Original registration |
| Batch revision | `Link.revision` | Positive integer | — | Number of the latest link change |
| Material lot | `Lot.number`, `Lot.material` | Text | — | Lot and material as received |
| QC status | `Lot.state` | State | — | Quarantine, Released, Rejected or Cancelled |
| Shipment | `Link.shipment` | Text | — | Outgoing shipment number |
| Source document | `Link.document`, `Link.version` | Text | — | Reference and version of the supporting record |
| Recorded on each row | `Link.recorded_by`, `Link.recorded_at` | User, date and time | — | Who recorded this reference and when |
| Link history | `Link.revision`, `Link.replaces`, `Link.withdrawn`, `Link.reason` | Number, action and text | — | Each change with its subject, reference, reason, user and time |
| Columns | `UserPreference.value` | Column order and visibility | No | The lot or shipment number stays first. Quality staff always see their actions |
| Rows per page and page | — | Numbers | No | Page size and position for lots, shipments or changes |

## Rules and hidden logic

- A link is current until a correction replaces it or a withdrawal ends it. A correction keeps the lot or shipment and replaces the document reference. A withdrawn link stays in history.
- The revision advances once for each change to either table. Both tables and the history use the same revision when the page opens. The QC status comes from the lot record.
- Materials and shipments sort by number. History starts with revision 1. Each section pages separately with 25 rows by default, or 50 or 100. The section names for paging are `lots`, `shipments` and `changes`.
- Each table uses its own saved column layout. Without a saved layout, **Recorded** and then **Source document** can be hidden on narrow screens. Open **Columns** to show them. A saved layout cannot grant access to quality actions.
- The header says "No materials linked" if the last material was withdrawn, even when shipment links remain.
- Reading the batch makes no change and records no signature or manufacturing audit event.

## Related pages

- [Manufacturing batches](/manufacturing/)
- [Material lots](/lots/)
- Lot record, Record material use, Record shipment, Correct reference and Withdraw link
