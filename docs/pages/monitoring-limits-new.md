---
title: Draft monitoring limits
urls: monitoring:limits_new
views: monitoring.views.limits_new
templates: catalog/form.html
models: monitoring.Point, monitoring.Limits, monitoring.LimitLine, core.AuditEvent
reviewed: 2026-12-01
summary: Draft the next version of a monitoring point's limits, with its classification and basis. Quality only. The draft starts with the parameters in force. Another quality person approves it.
---

## Common tasks

### Draft the next version

1. Enter the [[Classification]] if the point's area has one, and state the [[Basis of the limits]].
2. Enter the [[Reason for change]] and select [[Save draft]]. The draft opens.
3. Add or remove parameters on the draft's page, then ask another quality person to approve it.

### Leave without drafting

1. Select [[Cancel]]. Nothing is created.

## Good to know

- A point has one draft at a time. If it has one, the page sends you to that draft instead.
- The draft copies the parameters and trend rules of the version in force, or of the latest approved version if none is in force now. A first version starts empty and has no trend rule.
- Drafting does not change how samples are judged. Only approval does.
- You cannot approve a draft you drafted, or one you changed later.

## Purpose

Creates the next draft version of a point's limits.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- A point with a draft gives "CODE has a draft version: change that draft." and goes to the draft.

## Layout

- **Header**: title "Draft limits · CODE" and an introduction: "The draft starts with the parameters of the version in force, if any; add or remove parameters on the draft's page. Another quality person approves it with a signature, and samples taken from then on are judged by it."
- **Record** panel: Point, Kind.
- **Form sections**: Limits (Classification, Basis of the limits) and Change control (Reason for change). The classification and basis start as those of the version in force. Buttons **Cancel** (to the point) and **Save draft**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Save draft** | Point not retired, no draft | Quality | Creates the draft; message "Limits vN drafted."; opens the limits record |
| **Cancel** | Always | Quality | Returns to the point |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Classification | `Limits.classification` | Text, max 60 | No | The grade, class or zone of the point's area as the laboratory's procedure names it, for example Grade B, ISO 7 or Zone 2. Leave empty where none applies |
| Basis of the limits | `rationale` | Text | Yes | Where the levels and limits come from: the guideline or procedure, the qualification data or the history of results |
| Reason for change | audit reason | Text, max 2000 | Yes | Stored in the audit event |

## Rules and hidden logic

- **Checks on saving** (under the point's lock): the point is not retired ("CODE is retired: it takes no new limits."); it has no draft ("CODE has a draft version: change that draft instead."); the basis is not empty; "A reason is required."
- **Effect**: the draft takes the next version number, you are its drafter, and its parameters, and its trend rules with their numbers, are copies of those of the version in force (or the latest approved one). Change the rules with Set trend rules. Audit event `monitoring_limits.drafted` records the version, where its parameters came from and the parameters, with your reason.
- **Independence**: drafting makes you the drafter, so you cannot approve this version.

## Related pages

- Monitoring point record
- Limits record (opens after saving)
- Add parameter, Approve limits
