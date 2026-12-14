---
title: Confirm no production
urls: stability:no_production
views: stability.programme_views.no_production
templates: ops/form.html
models: stability.NoProduction, stability.Protocol, stability.ProductionFacts, core.AuditEvent
reviewed: 2026-12-14
summary: Quality can confirm that no batch of this material was produced in this packaging type in the stated year. This applies only to the selected line.
---

## Common tasks

### Confirm that nothing was produced

1. Check the material, year, packaging and number of lots still to place.
2. Check the production record for this year. If it supports the confirmation, explain the evidence in [[Reason]].
3. Select [[Confirm no production]]. The yearly line opens with your confirmation.

### Leave the line open

1. If you cannot rule out production, select [[Cancel]].
2. Check the lots that still need production facts before returning to this page.

## Good to know

- An empty candidate list alone cannot establish that nothing was produced.
- Another packaging type or year needs its own evidence.
- Recording production later retires this confirmation. The original reason remains on the yearly line.

## Purpose

Record an explicit, attributed statement for one protocol code, material, manufacture year and primary packaging type.

## Who can use it

Only a signed-in quality user can open or submit this page. Other roles, including administrator alone, receive 403.

## Layout

The form identifies the material, year, packaging and number of lots still to place. The shared dialog or its full-page fallback asks for a reason.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Confirm no production | No current production or existing confirmation for the line | Quality | Saves the statement and returns to the yearly line |
| Cancel | Always | Quality | Leaves the record unchanged |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Material, year and packaging | `NoProduction.protocol`, `NoProduction.year`, `NoProduction.packaging` | Display | Automatic | Selected from the current yearly line |
| Reason | `NoProduction.reason` | Text, up to 2,000 characters | Yes | Why the laboratory can confirm that none was produced |

## Rules and hidden logic

- This action is available only for a line in force. If the version has changed, reopen it from Stability. A replaced line can return 404.
- Even a rejected or cancelled lot with a current record of production in this packaging and year prevents confirmation. If the evidence is already present, opening the form returns to the line with a message. A blank reason or a conflict during save produces a form error with status 422.
- The confirmation, person, time, reason and `stability.no_production_confirmed` audit event are saved together. No PIN or signature is requested.
- A later record of production takes precedence. Correcting that record later cannot reinstate an old confirmation automatically.

## Related pages

- [Stability and retention](/stability/)
- [Reminders](/planning/reminders/)
- The yearly line and its protocol
