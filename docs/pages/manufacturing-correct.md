---
title: Correct reference
urls: manufacturing:correct
views: manufacturing.views.revise
templates: manufacturing/form.html
models: manufacturing.Batch, manufacturing.Link, quality.Lot
reviewed: 2026-12-14
summary: Replace a document reference or its version while keeping the same batch and material lot or shipment. The previous reference stays in history.
---

## Common tasks

### Correct the document or version

1. Check the batch and the lot or shipment at the top of the form.
2. Change [[Source document]], [[Document version]] or both.
3. Explain the correction in [[Reason]] and select [[Correct reference]].
4. Check the new reference and the earlier entry in [[Link history]].

### Fix a wrong lot or shipment

1. Select [[Cancel]] to return to the batch.
2. Select [[Withdraw link]] on the wrong row and explain why.
3. Use [[Record material use]] or [[Record shipment]] on the correct batch.

## Good to know

- Only the source reference can change here. Check the batch, lot and shipment before saving.
- The reason alone cannot replace an existing reference.
- If the batch changed while the form was open, reload the batch and check both tables before trying again.

## Purpose

Correct the supporting document reference for one current link while keeping the earlier evidence.

## Who can use it

Sign-in and the **quality** role are required. Other users do not see the action and signed-in requests without quality receive 403.

## Layout

The form shows the system, batch, revision, lot or shipment and current reference. Document and version start with their current values. The reason starts empty. Errors appear on the form.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Correct reference** | Always | Quality | Adds a linked correction and opens the batch with "Reference corrected." |
| **Cancel** | Always | Quality | Returns to the batch without saving |
| **Lots**, **Manufacturing batches** or batch number | Page breadcrumbs | Quality | Opens the corresponding list or batch |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Source system, batch number and revision | `Batch.system`, `Batch.number`, `Link.revision` | Text and number | — | Identifies the batch and its latest change |
| Lot or shipment and current reference | `Link.lot`, `Link.shipment`, `Link.document`, `Link.version` | Text | — | The existing link and evidence |
| Source document | `Link.document` | Text, max 160 | Yes | Record in the source system supporting this link |
| Document version | `Link.version` | Text, max 80 | Yes | Revision or dated issue |
| Reason | `Link.reason` | Text | Yes | Why the correction was needed |
| Expected revision (`expected_revision`, hidden) | — | Positive integer | Yes | Batch revision when the form opened |

## Rules and hidden logic

- Entries are trimmed and cannot be blank. The document and version each take a single line. Keeping both unchanged gives "The source document and version have not changed."
- The batch and the lot or shipment stay fixed. The previous entry remains in history. Only a current link can be corrected. Opening a superseded or withdrawn entry returns to the batch with the change warning.
- A change to any material or shipment in the meantime stops the save. "The batch links changed. Reload the batch and check the current links before continuing."
- The new entry advances the batch revision by one. The user, time and reason are kept with the change and the audit event `manufacturing.link_corrected`. No electronic signature is requested and no lot decision changes.

## Related pages

- [Manufacturing batches](/manufacturing/)
- Manufacturing batch
