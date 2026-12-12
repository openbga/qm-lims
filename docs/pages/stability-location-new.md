---
title: New storage location
urls: stability:location_new
views: stability.storage_views.location_new
templates: ops/form.html
models: stability.StorageLocation, core.AuditEvent
reviewed: 2026-12-04
summary: Add a place where reserve samples are kept to the register, with the storage condition it keeps. A location cannot be changed once recorded.
---

## Common tasks
### Record a storage location
1. Enter the [[Code]] and [[Name]], for example a room, cabinet or freezer.
2. Enter the [[Storage condition]] it keeps, worded as the product labelling states it.
3. Choose the [[Equipment]] that keeps the condition, if it is in the equipment register.
4. Enter a [[Reason]] and select [[Record storage location]].
### Cancel without recording
1. Select [[Cancel]]. Nothing is recorded.
## Good to know
- A location cannot be edited after you save. Check the code and the storage condition first.
- The code must be unique in the register.
- A reserve sample can be placed in a location only while it is in use, and only locations in use are offered.
- [[Equipment]] is optional: type to search the equipment register by asset ID, description or category.

## Purpose

Add a storage location to the register so reserve samples can be placed in it and moved to it.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority.

## Layout

- Breadcrumbs (Stability and retention, Storage locations, New storage location), title, the introduction ("A location cannot be changed once recorded. Name the condition it keeps as the product labelling states it, so a reserve sample is placed where its condition is kept."), the form and a **Cancel** / submit row. With JavaScript the form opens in the shared form dialog (medium); the full page stays the fallback.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record storage location** | Always | Analyst, Quality | Saves, shows "Storage location <code> recorded." and opens the location record; refusals appear as an error summary and your entries are kept (status 422) |
| **Cancel** | Always | Any | Returns to the Storage locations list without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Code | `StorageLocation.code` | Text, max 40, unique | Yes | Short identifier, shown first everywhere |
| Name | `StorageLocation.name` | Text, max 160 | Yes | What the place is |
| Storage condition | `StorageLocation.condition` | Text, max 120 | Yes | Help text gives examples such as 15–25 °C, 2–8 °C or −20 °C, protected from light |
| Equipment | `StorageLocation.equipment` | Searchable choice from the equipment register (asset ID · description) | No | The refrigerator, freezer or chamber that keeps the condition |
| Reason | `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the event |

## Rules and hidden logic

- A new location starts In use at revision 1 and records you as the person who recorded it.
- A duplicate code is refused with the standard unique-field message and nothing is saved.
- Event `storage.recorded` with your reason.
- Not enforced by this page: that the stated condition is really kept by the place or its equipment; the page records what you enter.

## Related pages

- [Storage locations](/stability/locations/)
- Storage location record (opened after saving)
