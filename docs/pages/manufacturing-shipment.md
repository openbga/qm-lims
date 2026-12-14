---
title: Record shipment
urls: manufacturing:shipment
views: manufacturing.views.add
templates: manufacturing/form.html
models: manufacturing.Batch, manufacturing.Link, quality.Lot
reviewed: 2026-12-14
summary: Link a shipment to a manufacturing batch using the shipment number and the document that shows the batch was included.
---

## Common tasks

### Link a shipment to this batch

1. Check the source system and batch number against the dispatch record.
2. Enter the complete [[Shipment number]], including capital letters.
3. Enter the [[Source document]], [[Document version]] and [[Reason]] for the link.
4. Select [[Record shipment]] and check [[Shipments]] on the batch.

### Record a shipment that contains several batches

1. Record the shipment on each batch in the same source system, using the same number each time.
2. On a batch, select the shipment number under [[Shipments]].
3. Check that the list contains all the expected batches.

## Good to know

- Each batch can have several shipments. The same shipment can be linked only once at a time on each batch.
- The source system comes from the batch. Check it if another system also uses this shipment number.
- The reference records what the manufacturer reported. It does not authorize dispatch or contact the source system.

## Purpose

Associate this batch with an outgoing shipment so staff can trace the shipment back to its batches and materials.

## Who can use it

Sign-in and the **quality** role are required. Other users do not see the action and signed-in requests without quality receive 403.

## Layout

The form shows the system, batch number and revision above the shipment number, document, version, reason and actions. Errors appear on the form.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record shipment** | Always | Quality | Adds the shipment and returns to the batch with "Shipment recorded." |
| **Cancel** | Always | Quality | Returns to the batch without saving |
| **Lots**, **Manufacturing batches** or batch number | Page breadcrumbs | Quality | Opens the corresponding list or batch |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Source system, batch number and revision | `Batch.system`, `Batch.number`, `Link.revision` | Text and number | — | Identifies the batch and its latest change |
| Shipment number | `Link.shipment` | Text, max 120 | Yes | Outgoing shipment identifier in this batch's source system |
| Source document | `Link.document` | Text, max 160 | Yes | Record in the source system supporting this link |
| Document version | `Link.version` | Text, max 80 | Yes | Revision or dated issue |
| Reason | `Link.reason` | Text | Yes | Why this shipment is being linked |
| Expected revision (`expected_revision`, hidden) | — | Positive integer | Yes | Batch revision when the form opened |

## Rules and hidden logic

- Visible fields start empty. Entries are trimmed and cannot be blank. The number, document and version each take a single line.
- A duplicate exact shipment number on this batch gives "This batch already has the link. Check its source document." A withdrawn shipment can be recorded again.
- A shipment can be linked even if the last material link has been withdrawn. The batch then flags the missing material link.
- A change to any material or shipment in the meantime stops the save. "The batch links changed. Reload the batch and check the current links before continuing."
- The new entry advances the batch revision by one. The user, time and reason are kept with the change and the audit event `manufacturing.link_recorded`. No electronic signature is requested and no lot decision changes.

## Related pages

- [Manufacturing batches](/manufacturing/)
- Manufacturing batch
