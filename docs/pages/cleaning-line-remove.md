---
title: Remove location or residue
urls: cleaning:line_remove
views: cleaning.views.line_remove
templates: ops/form.html
models: cleaning.Location, cleaning.Residue, cleaning.Version, core.AuditEvent
reviewed: 2026-12-16
summary: Remove a location with its residues, or one residue, from a draft cleaning plan version. Quality only.
---

## Common tasks

### Remove a line

1. Enter the [[Reason]].
2. Select [[Remove]]. You return to the version.

### Leave without saving

1. Select [[Cancel]]. Nothing changes.

## Good to know

- Only a draft changes; approved versions keep their locations and residues.
- Removing a location removes its residues too.
- The removal is in the version's history with what was removed.

## Purpose

Removes a location or a residue from a draft version.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.

## Layout

- **Header**: title "Remove location CODE and its residues" or "Remove residue CODE of LOCATION".
- **Form**: Reason. Buttons **Cancel** and **Remove**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Remove** | Draft | Quality | Removes it; message "Removed ..." |
| **Cancel** | Always | Quality | Returns to the version |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Expected revision (hidden) | `Version.revision` | Integer | Yes | Revision shown when the page opened; a different current revision gives "Record changed. Reload before saving." |
| Reason | — (audit event reason) | Text, max 2000 | Yes | Why the change is made; stored in the audit event |

## Rules and hidden logic

- **Audit**: cleaning_version.location_removed or cleaning_version.residue_removed.
- **Database**: removal is refused once the version is approved.

## Related pages

- Cleaning plan version
