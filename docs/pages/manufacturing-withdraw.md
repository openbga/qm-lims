---
title: Withdraw link
urls: manufacturing:withdraw
views: manufacturing.views.revise
templates: manufacturing/form.html
models: manufacturing.Batch, manufacturing.Link, quality.Lot
reviewed: 2026-12-14
summary: Withdraw an incorrect material or shipment link from current searches. The batch history keeps the original reference and the reason for withdrawal.
---

## Common tasks

### Withdraw an incorrect link

1. Check the system, batch, lot or shipment, and the document reference.
2. Explain the mistake in [[Reason]].
3. Select [[Withdraw link]].
4. Check [[Link history]] for the new entry and the earlier evidence.

### Keep the link and correct only its evidence

1. Select [[Cancel]] to return to the batch.
2. Select [[Correct reference]] on the current row.

## Good to know

- Withdrawal removes only this link. The batch, lot and other links remain.
- A withdrawn material link no longer prevents cancellation of a lot received in error. Other batches and the usual checks still apply.
- If you withdrew a link by mistake, record a new one with its source document and reason.
- Withdrawing the last material link leaves any shipments on the batch. The batch then shows [[No materials linked]].

## Purpose

End a mistaken link to this batch while keeping its original evidence and the reason for the change.

## Who can use it

Sign-in and the **quality** role are required. Other users do not see the action and signed-in requests without quality receive 403.

## Layout

The form identifies the system, batch, revision, lot or shipment and supporting reference. A warning explains the effect on current searches. The reason starts empty. Errors appear on the form.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Withdraw link** | Always | Quality | Ends this link and opens the batch with "Link withdrawn." |
| **Cancel** | Always | Quality | Returns to the batch without saving |
| **Lots**, **Manufacturing batches** or batch number | Page breadcrumbs | Quality | Opens the corresponding list or batch |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Source system, batch number and revision | `Batch.system`, `Batch.number`, `Link.revision` | Text and number | — | Identifies the batch and its latest change |
| Lot or shipment and reference | `Link.lot`, `Link.shipment`, `Link.document`, `Link.version` | Text | — | Link and evidence being withdrawn |
| Reason | `Link.reason` | Text | Yes | Why this link was incorrect |
| Expected revision (`expected_revision`, hidden) | — | Positive integer | Yes | Batch revision when the form opened |

## Rules and hidden logic

- The reason cannot be empty or just spaces. The withdrawal keeps the previous reference. To link a different lot or shipment, record it separately on the right batch.
- Only a current link can be withdrawn. Opening a superseded or already withdrawn entry returns to the batch with the change warning.
- The link leaves current counts and trace searches. The withdrawal and all previous entries remain in batch history.
- A change to any material or shipment in the meantime stops the save. "The batch links changed. Reload the batch and check the current links before continuing."
- The new entry advances the batch revision by one. The user, time and reason are kept with the change and the audit event `manufacturing.link_withdrawn`. No electronic signature is requested and no lot decision changes.

## Related pages

- [Manufacturing batches](/manufacturing/)
- Manufacturing batch
