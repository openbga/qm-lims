---
title: Resource use
urls: laboratory:use_list
views: laboratory.views.use_list
templates: ops/list.html
models: worksheets.Worksheet, laboratory.ResourceUse
reviewed: 2026-12-14
summary: Find recorded equipment and reagent use by worksheet, sample, lot, test or resource. Check who recorded it and when, or record a new use.
---

## Common tasks
### Find uses
1. Enter a worksheet number or title, sample reference, lot number, QC batch number, test code, asset ID or reagent lot identifier in [[Search]].
2. Select [[Apply]], then select a resource or the work to open it.
### Record a new use
1. Select [[New use]]. It shows only for the analyst role.
2. Fill in the form on that page. Your qualification and every resource are checked first.
### See every use again
1. Select [[Clear all]] to remove the search.
## Good to know
- Refused attempts are not listed here. They are kept in the audit trail.
- Uses cannot be edited or deleted.
- Search for the full worksheet number, such as WS-42, or part of the title. A sample reference or lot number also finds guided steps linked to that sample.
- The newest use comes first.

## Purpose

Append-only record of the eligible equipment and reagents used for work.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- Reading is allowed for these roles; **New use** is hidden from everyone but Analyst, and the server refuses others on the form with 403.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action buttons, and the server refuses every action (403). Admin plus a laboratory role keeps that role's actions; independence rules (no self-review) apply to everyone.

## Layout

- A guided step that records a resource identifies the worksheet by its number and title. Select the work reference to open the worksheet.

- **Section tabs**: Overview, Equipment, Calibrations, Qualifications, Training, Reagents and standards, Stock items, Consumables, Contract laboratories, Resource use. These links stay in one row above the header. Scroll sideways when space is limited; the current page is highlighted and brought into view. Anyone who can read Laboratory operations can use every section link.
- **Header**: title and a **New use** button for Analyst. The introduction is below the title and action row.
- **Search** checks sample references, lot and QC batch numbers, work IDs, worksheet titles, activities, test codes, equipment asset IDs and reagent lot identifiers. It ignores case and accepts part of the text. To search by a worksheet number with **WS-**, give the full number without leading zeros.
- A sample or lot search includes uses on the sample, its analytical tests and its worksheets. A stability study identifier or its lot number finds uses on the study’s pull tests. A QC batch number finds uses recorded against that batch. The search covers all matching work before paging.
- **Apply** runs the search. **Clear all** appears when a filter is set. The address keeps the search and sort. There is no Status filter.
- **Table**: Used (time), Resource (links), Work, Activity, Test, By. Sort by Used (newest first by default). Sortable headers toggle ascending/descending.
- **Footer**: "Showing x–y of N", **Rows per page** (25, 50, 100) and a pager.
- **Empty states**: "No records yet" ("Record the equipment and reagents used for a sample before testing.", with **New use** for Analysts); "Nothing matches these filters" with **Clear filters**; "These filters cannot be applied" for an invalid filter value.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New use** | Your role can create it | Analyst | Opens the New use form |
| **Apply** / **Clear all** | Always / when a filter is set | Any reader | Reloads the list with or without the filter |
| Column headers, pager, **Show** | Always | Any reader | Sorts, pages or changes rows per page over the whole list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Used | `ResourceUse.used_at` | Date and time with zone | — | When the use was recorded (server time) |
| Resource | `ResourceUse.equipment` or `.reagent_lot` | Link | — | Equipment asset ID or reagent lot identifier; each row has exactly one |
| Work | `ResourceUse.context_type`, `.context_id` | Text or link | — | Worksheet number and title, sample reference, analytical test with lot and sample or stability pull, or QC batch number. The link opens the worksheet, sample’s lot, test or batch |
| Activity | `ResourceUse.activity` | Text | — | Method or activity the analyst was qualified for |
| Test | `ResourceUse.test_code` | Text | — | Test code, if given |
| By | `ResourceUse.used_by` | User | — | The analyst who recorded it |

## Rules and hidden logic

- **Order**: Used, newest first, by default; only Used is sortable. Ties break on record number. Unknown sort keys fall back to the default.
- Recording a use, a testing result or a guided worksheet step checks the resources and records each use with its evidence. You cannot edit or delete it. Correcting a note keeps that original use.
- Unknown work types or IDs, including those with leading zeros, non-ASCII digits or an oversized number, keep the recorded type and ID as text. They do not link to a record.
- Refused attempts are not listed here; they are audit events.
- An operator can preserve every equipment use with `archive_records --laboratory --equipment-uses`. The archive keeps the work type and ID, who used the equipment, when and the evidence of eligibility. Reagent use rows stay outside this selection.

## Related pages

- [Equipment](/laboratory/equipment/)
- [Reagents and standards](/laboratory/reagents/)
- [Worksheets](/worksheets/)
