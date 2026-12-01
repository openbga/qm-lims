---
title: Remove limits parameter
urls: monitoring:line_remove
views: monitoring.views.line_remove
templates: catalog/form.html
models: monitoring.LimitLine, monitoring.Limits, core.AuditEvent
reviewed: 2026-12-01
summary: Remove a parameter from a draft limits version of a monitoring point, with a reason. Quality only. Whoever removes a parameter cannot approve the draft.
---

## Common tasks

### Remove a parameter

1. Check the [[Parameter]] and [[Limits]] shown.
2. Enter the [[Reason for change]] and select [[Remove parameter]]. You return to the limits record.

### Keep the parameter

1. Select [[Cancel]]. Nothing changes.

## Good to know

- Only a draft loses parameters. An approved version never changes.
- The removal is recorded in the draft's history with your reason and the parameter's values.
- Removing a parameter makes you one of the draft's authors: you cannot approve it.
- If the draft changed while the page was open, the page refuses with "Record changed. Reload before saving."

## Purpose

Removes one parameter from a draft limits version.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- An approved version gives "CODE vN is approved: draft a new version instead." and returns to the record. A parameter that is not on the version gives 404.

## Layout

- **Header**: title "Remove parameter · CODE vN" and an introduction: "Removal from a draft is recorded in its history with your reason."
- **Record** panel: Parameter, Limits (the alert level and action limit in words).
- **Form**: Reason for change, with a hidden expected revision. Buttons **Cancel** (to the limits record) and **Remove parameter**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Remove parameter** | Draft | Quality | Removes; message "<name> removed from CODE vN."; returns to the limits record |
| **Cancel** | Always | Quality | Returns to the limits record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason for change | audit reason | Text, max 2000 | Yes | Stored in the audit event |
| Expected revision (hidden) | `Limits.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Checks on saving** (under lock): the version is still a draft; the revision is unchanged; "A reason is required."
- **Effect**: the parameter is deleted from the draft, the version's revision rises by 1 and audit event `monitoring_limits.line_removed` records the parameter's values with your reason.
- **Independence**: this event makes you an author of the draft, so you cannot approve it.
- **Database guards**: parameters of an approved version cannot be removed.

## Related pages

- Limits record
- Add parameter
