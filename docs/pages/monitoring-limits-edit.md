---
title: Change draft monitoring limits
urls: monitoring:limits_edit
views: monitoring.views.limits_edit
templates: catalog/form.html
models: monitoring.Limits, monitoring.Point, core.AuditEvent
reviewed: 2026-12-01
summary: Change the classification or the basis of a draft limits version of a monitoring point. Quality only. Whoever changes a draft cannot approve it.
---

## Common tasks

### Change a draft

1. Change the [[Classification]] or the [[Basis of the limits]].
2. Enter the [[Reason for change]] and select [[Save draft]]. You return to the limits record.

### Leave the draft as it is

1. Select [[Cancel]]. Nothing changes.

## Good to know

- This page changes only the classification and the basis. Add or remove parameters from the limits record.
- Changing a draft makes you one of its authors: you cannot approve it afterwards.
- An approved version cannot be changed. The page sends you back to it and says to draft a new version.
- Saving with nothing different from the stored draft is refused with "Nothing was changed."

## Purpose

Changes a draft limits version before it is approved.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.

## Layout

- **Header**: title "Change draft · CODE vN".
- **Record** panel: Point.
- **Form sections**: Limits (Classification, Basis of the limits), filled with the draft's values, and Change control (Reason for change), with a hidden expected revision. Buttons **Cancel** (to the limits record) and **Save draft**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Save draft** | Draft | Quality | Saves; message "Draft CODE vN saved."; returns to the limits record |
| **Cancel** | Always | Quality | Returns to the limits record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Classification | `Limits.classification` | Text, max 60 | No | Grade, class or zone of the point's area |
| Basis of the limits | `rationale` | Text | Yes | Where the levels and limits come from |
| Reason for change | audit reason | Text, max 2000 | Yes | Stored in the audit event |
| Expected revision (hidden) | `Limits.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Approved version**: opening the page for an approved version gives "CODE vN is approved: draft a new version instead." and returns to the record.
- **Checks on saving** (under lock): still a draft; the revision is unchanged ("Record changed. Reload before saving."); "Nothing was changed." when both values equal the stored ones; "A reason is required."
- **Effect**: the values are stored, the revision rises by 1 and audit event `monitoring_limits.changed` records the before and after with your reason.
- **Independence**: this event makes you an author of the draft, so you cannot approve it.

## Related pages

- Limits record
- Draft limits
- Approve limits
