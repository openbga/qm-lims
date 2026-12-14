---
title: Record material use
urls: manufacturing:material
views: manufacturing.views.add
templates: manufacturing/form.html
models: manufacturing.Batch, manufacturing.Link, quality.Lot
reviewed: 2026-12-14
summary: Add another material lot to a manufacturing batch and identify the source record that shows its use.
---

## Common tasks

### Link a material lot

1. Check the system and batch number against the manufacturer's record.
2. In [[Material lot]], search for the lot by number or material and select it.
3. Enter [[Source document]], [[Document version]] and [[Reason]].
4. Select [[Record material use]] and check the lot under [[Material lots]].

### Check a duplicate lot

1. Select [[Cancel]] and find the lot under [[Material lots]].
2. If only the document or version is wrong, select [[Correct reference]] on that row.

## Good to know

- A lot can appear in several batches. Each batch can have only one current link to that lot.
- Cancelled lots cannot be added. Quarantined or rejected lots may still need tracing.
- While the link is current, quality cannot cancel the lot as received in error.
- Recording a link does not authorize using the lot. The manufacturer's source record should explain the use.

## Purpose

Identify a further lot that the manufacturer recorded as used in this batch.

## Who can use it

Sign-in and the **quality** role are required. Other users do not see the action and signed-in requests without quality receive 403.

## Layout

The form shows the system, batch number and revision above the lot selector, document reference, reason and actions. Errors appear on the form.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record material use** | Always | Quality | Adds the linked lot and returns to the batch with "Material use recorded." |
| **Cancel** | Always | Quality | Returns to the batch without saving |
| **Lots**, **Manufacturing batches** or batch number | Page breadcrumbs | Quality | Opens the corresponding list or batch |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Source system, batch number and revision | `Batch.system`, `Batch.number`, `Link.revision` | Text and number | — | Identifies the batch and its latest change |
| Material lot | `Link.lot` | Lot | Yes | Existing lot named in the manufacturing record |
| Source document | `Link.document` | Text, max 160 | Yes | Record in the source system supporting this link |
| Document version | `Link.version` | Text, max 80 | Yes | Revision or dated issue |
| Reason | `Link.reason` | Text | Yes | Why this material is being linked |
| Expected revision (`expected_revision`, hidden) | — | Positive integer | Yes | Batch revision when the form opened |

## Rules and hidden logic

- Visible fields start empty. Entries are trimmed and cannot be blank. The document and version each take a single line.
- The selector searches by lot number or material. The system checks again at save time that the lot exists and has not been cancelled.
- A second current link gives "This batch already has the link. Check its source document." A lot whose link was withdrawn can be recorded again.
- A change to any material or shipment in the meantime stops the save. "The batch links changed. Reload the batch and check the current links before continuing."
- The new entry advances the batch revision by one. The user, time and reason are kept with the change and the audit event `manufacturing.link_recorded`. No electronic signature is requested and no lot decision changes.

## Related pages

- [Manufacturing batches](/manufacturing/)
- Manufacturing batch
