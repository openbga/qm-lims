---
title: New manufacturing batch
urls: manufacturing:new
views: manufacturing.views.batch_new
templates: manufacturing/form.html
models: manufacturing.Batch, manufacturing.Link, quality.Lot
reviewed: 2026-12-14
summary: Register a batch from the manufacturer's records and link its first material lot. Add more lots and shipments from the batch.
---

## Common tasks

### Record the first lot in a batch

1. Copy the [[Source system]] and [[Batch number]] from the manufacturer's records.
2. Search for the [[Material lot]] by lot number or material and select it.
3. Enter the [[Source document]], [[Document version]] and [[Reason]] for linking this lot.
4. Select [[New manufacturing batch]] and check the first lot on the batch record.

### Continue an existing batch

1. If this source system already has that batch, select [[Cancel]].
2. Find the batch on [[Manufacturing batches]] and open its number.
3. Select [[Record material use]] or [[Record shipment]] there.

## Good to know

- Check spelling and capital letters before saving. The system and batch number stay together permanently.
- A batch needs its first material lot. A cancelled lot cannot be added. A current link prevents cancellation of the lot as received in error.
- This records the manufacturer's evidence. It does not release the lot or approve use of the material.

## Purpose

Identify one manufacturing batch and the source record showing that it used an existing material lot.

## Who can use it

Sign-in and the **quality** role are required. Other users do not see the action and signed-in requests without quality receive 403.

## Layout

The dialog explains how to start the batch. The identifiers come first, then the material selector, evidence fields, reason and actions. Errors appear on the form.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New manufacturing batch** | Always | Quality | Saves the batch and first link together and opens the batch with "Manufacturing batch and material lot recorded." |
| **Cancel** | Always | Quality | Leaves the form without saving and returns to the list |
| **Lots** or **Manufacturing batches** | Page breadcrumbs | Quality | Opens that list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Source system | `Batch.system` | Text, max 80 | Yes | Consistent name of the manufacturer's record system |
| Batch number | `Batch.number` | Text, max 120 | Yes | Batch identifier in that system |
| Material lot | `Link.lot` | Lot | Yes | Existing lot named in the source document |
| Source document | `Link.document` | Text, max 160 | Yes | Reference to the record showing material use |
| Document version | `Link.version` | Text, max 80 | Yes | Revision or dated issue |
| Reason | `Link.reason` | Text | Yes | Why this link is being recorded |

## Rules and hidden logic

- All fields start empty. Outer spaces are removed. Identifiers and document fields must each be on one line. Blank values are refused.
- The exact system and number must be unique together. A duplicate gives "This source system already has that batch. Open the batch to add a link."
- The selector searches lot number and material. The lot must still exist and cannot be cancelled when saved. A record in quarantine or rejection can still need tracing.
- The first link starts revision 1. Both entries carry the user and time. Audit events `manufacturing.batch_recorded` and `manufacturing.link_recorded` are saved together. No signature or QC decision is made.
- If the batch identity is wrong, withdraw its links and record them on the correct batch. The original remains in history.

## Related pages

- [Manufacturing batches](/manufacturing/)
- [Material lots](/lots/)
- Manufacturing batch
