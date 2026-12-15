---
title: Edit identity
urls: laboratory:equipment_identity
views: laboratory.work_views.equipment_identity
templates: ops/form.html
models: laboratory.Equipment, laboratory.DeviceConnection, core.AuditEvent
reviewed: 2026-12-15
summary: Record the manufacturer, model and serial number from the instrument. The equipment history keeps your reason and both the previous and new values.
---

## Common tasks

### Record the details on the instrument

1. On the equipment record, select [[More]] and [[Edit identity]].
2. Enter [[Manufacturer]], [[Model]] and [[Serial number]] from the label on the instrument.
3. Give a [[Reason]] and select [[Save identity]].

### Correct a mistaken number

1. Check the asset number and change [[Serial number]]. Leave the other values as they are.
2. Explain the mistake in [[Reason]] and select [[Save identity]].
3. Check the change in [[History]] on the equipment record.

## Good to know

- The device connection keeps the serial number the instrument reports. Changing the number here leaves that connection alone.
- Clearing a field removes its current value. The earlier value stays in the history.
- If the equipment changed while you were editing, reload it and check the latest values.

## Purpose

Keep the physical instrument's identity with its equipment record.

## Who can use it

A signed-in user with the Quality role can read and submit the form. Other roles receive 403.

## Layout

The form opens in a dialog over the equipment record or on its own page with breadcrumbs. It shows the asset ID, the three current values, a reason field and the actions.

## Actions

- **Save identity** records the change and returns to the equipment record with “Equipment identity updated.”
- **Cancel** returns to the equipment without saving.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Manufacturer | `Equipment.manufacturer` | Up to 160 characters | No | Name on the instrument |
| Model | `Equipment.model` | Up to 120 characters | No | Model name or code |
| Serial number | `Equipment.serial_number` | Up to 120 characters | No | Number on the instrument |
| Reason | `AuditEvent.reason` | Up to 2,000 characters | Yes | Basis for the change |
| Expected revision (hidden) | `Equipment.revision` | Integer | Yes | Record version opened |

## Rules and hidden logic

The server checks the role and current revision. At least one value must change after trimming spaces. A missing reason, unchanged values or a stale revision returns the form with an error and status 422. Saving raises the revision by one and writes `equipment.identity_changed` with both sets of values and the reason in one transaction. No signature is required. The asset ID, data connection and service state stay unchanged.

## Related pages

- Equipment record
- Set data connection
