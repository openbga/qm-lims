---
title: Add limits parameter
urls: monitoring:line_new
views: monitoring.views.line_new
templates: catalog/form.html
models: monitoring.LimitLine, monitoring.Limits, core.AuditEvent
reviewed: 2026-12-01
summary: Add a parameter to a draft limits version: what is measured, its unit, and its alert level and action limit. Quality only. Whoever adds a parameter cannot approve the draft.
---

## Common tasks

### Add a parameter

1. Enter the [[Parameter code]] and the [[Parameter]], choose the [[Unit]] and the [[Result type]].
2. Choose whether the limits are [[Limits are]] not more than or not less than a value, then enter the [[Action limit]] and, if you want an early warning, the [[Alert level]].
3. Enter the [[Reason for change]] and select [[Add parameter]].

### Set limits for rest and operation

1. Add the parameter once with [[Applies to samples]] set to At rest, and again with In operation, using the same code, unit, result type and direction.

## Good to know

- The alert level must be on the safe side of the action limit: below it for not more than, above it for not less than.
- A count takes whole numbers of 0 or more. A numeric parameter takes any decimal.
- A parameter applies either to samples taken at any time, or separately at rest and in operation, never both.
- Adding a parameter makes you one of the draft's authors: you cannot approve it.

## Purpose

Adds one parameter, with its alert level and action limit, to a draft limits version.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- An approved version gives "CODE vN is approved: draft a new version instead." and returns to the record.

## Layout

- **Header**: title "Add parameter · CODE vN" and an introduction: "The alert level is an early warning and the action limit calls for an investigation; for limits that are not more than a value, the alert level is below the action limit. Where a parameter's limits differ at rest and in operation, add it once for each."
- **Record** panel: Point, Kind.
- **Form sections**: Parameter (Parameter code, Parameter, Unit, Result type), Limits (Limits are, Alert level, Action limit, Applies to samples) and Change control (Reason for change), with a hidden expected revision. Buttons **Cancel** (to the limits record) and **Add parameter**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Add parameter** | Draft | Quality | Adds the parameter; message "<name> added to CODE vN."; returns to the limits record |
| **Cancel** | Always | Quality | Returns to the limits record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Parameter code | `LimitLine.code` | Slug, max 60 | Yes | Short code of the parameter, for example viable-air or toc |
| Parameter | `name` | Text, max 160 | Yes | What is measured, for example Viable particles or Total organic carbon |
| Unit | `unit` | CFU/m³, CFU/4 h, CFU/plate, CFU/glove, CFU/swab, CFU/mL, CFU/100 mL, EU/mL, particles/m³, µS/cm, ppb, mg/L, mg/m³, °C, %, count | Yes | Unit of the readings; a fixed list |
| Result type | `result_type` | Count, Numeric (default Count) | Yes | Count: colonies or particles counted, a whole number. Numeric: a measured value such as conductivity or TOC |
| Limits are | `direction` | Not more than, Not less than (default Not more than) | Yes | Not more than: a result above a level is an excursion. Not less than: a result below it is one |
| Alert level | `alert` | Decimal, up to 8 places | No | An early warning: a result beyond it is an excursion to look into |
| Action limit | `action` | Decimal, up to 8 places | Yes | A result beyond it is an excursion to investigate |
| Applies to samples | `occupancy` | Taken at any time, At rest, In operation (default Taken at any time) | Yes | Where limits differ at rest and in operation, add the parameter once for each |
| Reason for change | audit reason | Text, max 2000 | Yes | Stored in the audit event |
| Expected revision (hidden) | `Limits.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Checks on saving** (under lock): the version is still a draft; the revision is unchanged ("Record changed. Reload before saving."); for a count the alert level and action limit are whole numbers of 0 or more ("A count's level or limit is a whole number, 0 or more."); "The alert level is below the action limit." for not more than, "The alert level is above the action limit." for not less than; "The version has this parameter for these samples." for a duplicate; "A parameter applies either to samples taken at any time, or separately at rest and in operation."; the unit, result type and direction equal those of the same code already in the version; "A reason is required."
- **Effect**: the parameter is stored, the version's revision rises by 1 and audit event `monitoring_limits.line_added` records the parameter with your reason.
- **Independence**: this event makes you an author of the draft, so you cannot approve it.

## Related pages

- Limits record
- Remove parameter, Approve limits
