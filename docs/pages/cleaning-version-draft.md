---
title: Draft new version
urls: cleaning:version_draft
views: cleaning.views.version_draft
templates: ops/form.html
models: cleaning.Version, cleaning.Location, cleaning.Residue, core.AuditEvent
reviewed: 2026-12-16
summary: Draft the next version of a cleaning plan as a copy of the version in force. Quality only.
---

## Common tasks

### Draft a new version

1. Enter the [[Reason]].
2. Select [[Draft version]]. The draft opens.

### Leave without saving

1. Select [[Cancel]]. Nothing changes.

## Good to know

- The draft copies the basis, visual inspection, clean hold time, locations and residues of the version in force.
- The version in force keeps applying until the draft is approved.
- A plan has one draft at a time; opening this page with a draft sends you to it.

## Purpose

Starts the next draft version of a plan.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.

## Layout

- **Header**: title "Draft new version · CODE" and an introduction.
- **Form**: Reason. Buttons **Cancel** and **Draft version**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Draft version** | No draft exists | Quality | Creates the draft; message "CODE vN drafted."; opens it |
| **Cancel** | Always | Quality | Returns to the plan |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | — (audit event reason) | Text, max 2000 | Yes | Why the change is made; stored in the audit event |

## Rules and hidden logic

- **Refusals**: "CODE has a draft version: change that draft instead."; "CODE has no approved version to start from."
- **Audit**: cleaning_version.drafted with the lines copied.

## Related pages

- Cleaning plan
- Cleaning plan version
