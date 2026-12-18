---
title: Add location
urls: cleaning:location_add
views: cleaning.views.location_add
templates: ops/form.html
models: cleaning.Location, cleaning.Version, core.AuditEvent
reviewed: 2026-12-16
summary: Add a sampling location, swab or rinse, to a draft cleaning plan version. Quality only.
---

## Common tasks

### Add a location

1. Enter the [[Location code]] and [[Location]], and choose the [[Technique]].
2. Enter the [[Reason]] and select [[Add location]].

### Leave without saving

1. Select [[Cancel]]. Nothing changes.

## Good to know

- Add the residues tested at the location next, from the version page.
- A location code is unique within the version.
- Only a draft takes new locations.

## Purpose

Adds a sampling location to a draft version.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.

## Layout

- **Header**: title "Add location · CODE vN".
- **Form**: the fields below. Buttons **Cancel** and **Add location**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Add location** | Draft | Quality | Adds it; message "Location CODE added." |
| **Cancel** | Always | Quality | Returns to the version |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Location code | `Location.code` | Slug, max 60 | Yes | "The version has a location with this code." when taken |
| Location | `Location.name` | Text, max 200 | Yes | Where on the equipment |
| Technique | `Location.technique` | Swab or Rinse | Yes | How it is sampled |
| Expected revision (hidden) | `Version.revision` | Integer | Yes | Revision shown when the page opened; a different current revision gives "Record changed. Reload before saving." |
| Reason | — (audit event reason) | Text, max 2000 | Yes | Why the change is made; stored in the audit event |

## Rules and hidden logic

- **Audit**: cleaning_version.location_added; the version's revision advances.

## Related pages

- Cleaning plan version
- Add residue
