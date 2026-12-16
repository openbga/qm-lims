---
title: Reserve samples
urls: stability:reserve_list
views: stability.views.reserve_list
templates: ops/list.html
models: stability.ReserveSample, stability.ReserveCustody, stability.StorageLocation
reviewed: 2026-12-16
summary: Every identified reserve sample: where it is kept, what is left against the minimum, its next visual examination, retention date and any active hold. Find a reserve, open it or record a new one.
---

## Common tasks
### Find a reserve sample
1. Type a reserve identifier or lot number in [[Search]] and select [[Apply]].
2. Select a reserve to open its record.
### Find reserves that need attention
1. Choose [[Visual examination due]], [[Below minimum quantity]] or [[Retention anchor not yet known]] in [[Status]] and select [[Apply]].
### See disposed reserves
1. Choose [[Disposed of]] in [[Status]] and select [[Apply]]. Choose [[Retained]] for the ones still kept.
### Record a new reserve sample
1. Select [[New reserve sample]]. It shows only to analysts and quality users.
2. Fill in the reserve on that page and select [[Record reserve sample]].
## Good to know
- [[Left]] is the quantity retained less every withdrawal, and Status is judged on it. [[Retained]] in the table is the date it was retained.
- Visual examination due means due within 30 days or overdue, for retained reserves examined yearly. Below minimum and retention anchor not known also list retained reserves only.
- [[Location]] is the current place, after any moves, or the text recorded for a reserve recorded before the storage register.
- [[Retain through]] stays blank while any obligation has no anchor date, or when none is recorded. [[Hold]] shows Active for a hold on the reserve or its whole lot.

## Purpose

Identified reserve samples with where each is kept, what is left against the minimum multiple of one test set, the next visual examination and holds. Disposal is signed on each record.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- Reading is allowed for these roles; **New reserve sample** is shown only to Analyst and Quality and the server refuses others with 403.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action buttons, and the server refuses every action (403). Admin plus a laboratory role keeps that role's actions; independence rules (no self-review) apply to everyone.

## Layout

- **Section tabs**: Overview, Protocols, Studies, Pulls, Reserves, Storage, Excursions, Holds, Shelf life, Reports. These links stay in one row above the header. Scroll sideways when space is limited; the current page is highlighted and brought into view. Anyone who can read Stability and retention can use every section link.
- **Header**: title and a **New reserve sample** button for Analyst, Quality. The introduction is below the title and action row.
- **Toolbar**: **Search** (reserve identifier or lot number, contains, case-insensitive) and **Status** (All, Below minimum quantity, Retention anchor not yet known, Visual examination due, Retained, Disposed of). **Apply** runs the filter; **Clear all** appears when any filter is set. Filters and sort live in the address.
- **Table**: Reserve (links to the record, lot number under it), Left (what is left, with unit), Retained (date), Location (current place), Status (Meets minimum, Below minimum or Disposed of), Next examination (the date, "Due <date>" within 30 days, "Overdue since <date>" after it; blank when not examined yearly or disposed of), Retain through (the latest date any obligation retains it to; blank while an obligation has no anchor date, or when none is recorded), Hold ("Active" when an active hold applies to the reserve or its whole lot). Sort by Retained (newest first by default), Reserve (identifier) or Lot (lot number).
- **Footer**: "Showing x–y of N", **Rows per page** (25, 50, 100) and a pager.
- **Empty states**: "No records yet" ("Record a reserve sample to track where it is kept, what is left, its examinations, retention and holds."); "Nothing matches these filters" with **Clear filters**; "These filters cannot be applied" for an invalid filter value.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New reserve sample** | Your role can create it | Analyst, Quality | Opens the New reserve sample form |
| **Apply** / **Clear all** | Always / when a filter is set | Any reader | Reloads the list with or without the filter |
| Column headers, pager, **Show** | Always | Any reader | Sorts, pages or changes rows per page over the whole list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reserve | `ReserveSample.identifier` | Text, link | — | Opens the record |
| Left | `ReserveSample.quantity`, `ReserveCustody.quantity`, `.quantity_unit` | Decimal with unit | — | Quantity retained less every withdrawal |
| Retained | `ReserveSample.retained_on` | Date | — | When it was retained |
| Location | `ReserveSample.location`, `ReserveCustody.to_location`, `.storage_location` | Text | — | Where the latest move took it, else where it was placed, else the text recorded |
| Status | `ReserveSample.state`, `.minimum_multiple` | Label | — | Meets minimum, Below minimum (on what is left) or Disposed of |
| Next examination | `ReserveSample.examination`, `ReserveExamination.examined_on` | Date label | — | Twelve months after the latest examination, or after the day retained |

## Rules and hidden logic

- Retention dates and the next examination date use the laboratory’s date format. The examination filter uses the same local day.
- **Below minimum quantity**: retained reserves whose left quantity is strictly below the minimum multiple times the quantity for one test set; a reserve at exactly the minimum meets it. Disposed reserves are excluded.
- **Retention anchor not yet known**: retained reserves with an obligation whose anchor date is not known yet.
- **Visual examination due**: retained reserves examined yearly whose next examination falls within 30 days or is overdue.
- **Retained** / **Disposed of**: by state.
- Not filtered by lot state or role; every reserve is listed. Page sizes 25, 50, 100.

## Related pages

- [Storage locations](/stability/locations/)
- [Holds](/stability/holds/)
- Reserve record (open a row)
- New reserve sample
