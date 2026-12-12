---
title: Storage locations
urls: stability:location_list
views: stability.storage_views.location_list
templates: ops/list.html
models: stability.StorageLocation, stability.ReserveSample
reviewed: 2026-12-07
summary: The register of places where reserve samples and lot samples are kept, each with the storage condition it keeps and how many of each it holds now. Find a location, open it or record a new one.
---

## Common tasks
### Find a storage location
1. Type part of a code, name or storage condition in [[Search]].
2. To see only places in use or retired, choose it in [[Status]], then select [[Apply]].
3. Select a location to open its record.
### Record a new storage location
1. Select [[New storage location]]. It shows only to analysts and quality users.
2. Fill in the form on that page and select [[Record storage location]].
### Check how many samples a place holds
1. Read the [[Reserve samples]] and [[Lot samples]] columns. Open the location to see which samples they are.
## Good to know
- [[Reserve samples]] counts retained reserves whose current place is that location, after any moves. Disposed reserves are not counted.
- [[Lot samples]] counts lot samples not disposed of whose current place is that location, after any moves.
- A location cannot be changed once recorded. It can only be retired, and only while it holds no retained reserve, no lot sample not disposed of and no aliquot not ended.
- A retired location stays in the register and in the custody records that name it. Nothing is placed or moved there afterwards.
- The list is ordered by location code unless you sort by another column.

## Purpose

The register of storage locations for reserve samples and lot samples (rooms, cabinets, shelves, refrigerators, freezers) with the storage condition each keeps.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- **New storage location** is shown to Analyst and Quality; the server refuses others with 403.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action buttons, and the server refuses every action (403). Admin plus a laboratory role keeps that role's actions.

## Layout

- **Section tabs**: the Stability and retention tabs, with **Storage** highlighted.
- **Header**: title "Storage locations" and a **New storage location** button for Analyst and Quality. The introduction says where reserve samples and lot samples are kept and that custody records show where one has been.
- **Toolbar**: **Search** (code, name or storage condition, contains, case-insensitive) and **Status** (All, In use, Retired), **Apply**, **Clear all**.
- **Table**: Location (code, linking to the record, with the name under it), Storage condition, Equipment (asset ID, hidden first on narrow panels), Reserve samples (count), Lot samples (count, hidden early on narrow panels), Status (In use or Retired). Sort by Location.
- **Empty states**: "No records yet" ("Record the rooms, cabinets, refrigerators and freezers where samples are kept, with the condition each keeps."); "Nothing matches these filters".

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New storage location** | Your role can create it | Analyst, Quality | Opens the New storage location form |
| **Apply** / **Clear all** | Always / when a filter is set | Any reader | Reloads the list with or without the filter |
| Column header, pager | Always | Any reader | Sorts or pages |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Location | `StorageLocation.code`, `.name` | Text, link | — | Code opens the record; name shown under it |
| Storage condition | `StorageLocation.condition` | Text | — | The condition the location keeps |
| Equipment | `StorageLocation.equipment` | Asset ID | — | Refrigerator, freezer or chamber from the equipment register, if any |
| Reserve samples | — | Count | — | Retained reserve samples whose current place is this location |
| Lot samples | — | Count | — | Lot samples, not disposed of, whose current place is this location |
| Status | `StorageLocation.state` | In use / Retired | — | Retired locations take no new placement |

## Rules and hidden logic

- **Filters and order**: Search matches code, name or storage condition; Status filters on state. Default order is by code; sorting by Location toggles ascending and descending. Filters and sort live in the address.
- **Count**: the number for the locations on the current page is computed from each retained reserve's latest move, or the place it was recorded in.
- **Permissions**: reading needs a stability reading role; creating needs Analyst or Quality.

## Related pages

- Storage location record (open a row)
- New storage location
- [Reserve samples](/stability/reserves/)
