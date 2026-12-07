---
title: Retire storage location
urls: stability:location_retire
views: stability.storage_views.location_retire
templates: ops/form.html
models: stability.StorageLocation, core.AuditEvent
reviewed: 2026-12-07
summary: Retire a storage location that holds no retained reserve sample, no lot sample not disposed of and no aliquot not ended, so that nothing is placed in it or moved to it afterwards. Quality users only. Its history stays.
---

## Common tasks
### Retire the location
1. Enter the [[Reason for retiring it]].
2. Select [[Retire location]]. The location becomes Retired and its record opens.
### Back out
1. Select [[Cancel]]. The location stays in use.
## Good to know
- If it still holds a retained reserve, a lot sample not disposed of or an aliquot not ended, the retirement is refused, naming the count. Move them, or end or dispose of them, first.
- A retired location cannot be reopened. Record a new location instead.
- Retiring keeps the location record and every custody record that names it.
- If someone changed the location after you opened this page, you must reload and review before retiring it.

## Purpose

Take a storage location out of use without deleting anything.

## Who can use it

- Sign-in required. Role: Quality; others (including Admin only accounts) receive 403.
- An account holding only the Admin role is refused (403). Admin plus Quality has exactly Quality's authority.

## Layout

- Breadcrumbs (Storage locations, the location code, Retire), title "Retire", the introduction ("Nothing is placed in or moved to a retired location. Its record and the custody records that name it stay. A location that holds a retained reserve sample, a lot sample not disposed of or an aliquot still stored is not retired."), the form and a **Cancel** / submit row. With JavaScript the form opens in the shared form dialog (small).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Retire location** | Always | Quality | Retires the location, shows "Storage location <code> retired." and returns to its record; refusals appear as an error summary (status 422) and your entry is kept |
| **Cancel** | Always | Any | Returns to the location record without retiring |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason for retiring it | `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the event |
| Expected revision (hidden) | `StorageLocation.revision` | Integer | Yes | The revision shown when the page opened |

## Rules and hidden logic

- **Preconditions**, checked again under a lock: the revision still matches ("Record changed. Reload and review before retiring it."); the location is in use ("Storage location <code> is already retired."); no retained reserve is held ("<code> holds <n> retained reserve sample(s). Move them to another location before retiring it."; no lot sample not disposed of is held ("<code> holds <n> lot sample(s) not disposed of. Move them to another location or record their disposal before retiring it."); no aliquot not ended is held ("<code> holds <n> aliquot(s) of lot samples. Move them to another location, or record them used up or disposed of, before retiring it.").
- **Effect**: state becomes Retired, the retirement time is set, the revision rises by 1 and event `storage.retired` is written with your reason, in one transaction.
- Not a signature: this page asks for no PIN.

## Related pages

- Storage location record (where this is opened and where you return)
- [Storage locations](/stability/locations/)
