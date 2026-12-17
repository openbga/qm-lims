---
title: Change draft
urls: cleaning:version_change
views: cleaning.views.version_change
templates: ops/form.html
models: cleaning.Version, core.AuditEvent
reviewed: 2026-12-16
summary: Change a draft plan version's basis, visual inspection and clean hold time. Quality only; whoever changes a draft cannot approve it.
---

## Common tasks

### Change the draft

1. Edit [[Basis of the limits]], [[Visual inspection]] or [[Clean hold time (hours)]].
2. Enter the [[Reason]] and select [[Save draft]].

### Leave without saving

1. Select [[Cancel]]. Nothing changes.

## Good to know

- Whoever changes a draft cannot approve it.
- Saving without a change is refused: "Nothing was changed."
- An approved version sends you back to it: draft a new version instead.

## Purpose

Changes the text fields of a draft version.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.

## Layout

- **Header**: title "Change draft · CODE vN".
- **Form**: the fields below. Buttons **Cancel** and **Save draft**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Save draft** | Draft | Quality | Saves with a new revision; message "CODE vN changed." |
| **Cancel** | Always | Quality | Returns to the version |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Basis of the limits | `Version.basis` | Text | Yes | Where the locations and limits come from |
| Visual inspection | `Version.visual_inspection` | Text | Yes | What is checked and what passes |
| Clean hold time (hours) | `Version.clean_hold_hours` | Whole number, 1 to 8760 | No | Longest time from the end of cleaning to sampling |
| Expected revision (hidden) | `Version.revision` | Integer | Yes | Revision shown when the page opened; a different current revision gives "Record changed. Reload before saving." |
| Reason | — (audit event reason) | Text, max 2000 | Yes | Why the change is made; stored in the audit event |

## Rules and hidden logic

- **Audit**: cleaning_version.changed with before and after.
- **Stale page**: "Record changed. Reload before saving."

## Related pages

- Cleaning plan version
