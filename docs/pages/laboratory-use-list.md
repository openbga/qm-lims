---
title: Resource use
urls: laboratory:use_list
views: laboratory.views.use_list
templates: ops/list.html
models: laboratory.ResourceUse
reviewed: 2026-12-14
summary: Append-only record of the equipment and reagent lots used for work, by whom and when. Find the uses for a sample, lot, test or resource, or record a new use.
---

## Common tasks
### Find uses
1. Type a sample reference, lot number, QC batch number, test code, asset ID or reagent lot identifier in [[Search]].
2. Select [[Apply]], then select a resource or the work to open it.
### Record a new use
1. Select [[New use]]. It shows only for the analyst role.
2. Fill in the form on that page. Your qualification and every resource are checked first.
### See every use again
1. Select [[Clear all]] to remove the search.
## Good to know
- Refused attempts are not listed here. They are kept in the audit trail.
- Uses cannot be edited or deleted.
- Uses recorded while entering results in testing appear here too.
- The newest use comes first.

## Purpose

Append-only record of the eligible equipment and reagents used for work.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- Reading is allowed for these roles; **New use** is hidden from everyone but Analyst, and the server refuses others on the form with 403.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action buttons, and the server refuses every action (403). Admin plus a laboratory role keeps that role's actions; independence rules (no self-review) apply to everyone.

## Layout

- **Section tabs**: Overview, Equipment, Calibrations, Qualifications, Training, Reagents and standards, Stock items, Consumables, Contract laboratories, Resource use. These links stay in one row above the header. Scroll sideways when space is limited; the current page is highlighted and brought into view. Anyone who can read Laboratory operations can use every section link.
- **Header**: title and a **New use** button for Analyst. The introduction is below the title and action row.
- **Toolbar**: **Search** (a sample reference, a lot number, a QC batch number or work ID, activity, test code, equipment asset ID or reagent lot identifier; case-insensitive "contains"; searching a sample reference finds the uses recorded for that sample, whether the work was recorded against the sample or against one of its native analytical tests; searching a lot number finds uses recorded against the lot's samples and analytical tests; searching a stability study identifier, or the lot number of a stability study, finds uses recorded against the tests of that study's pulls; searching a QC batch number finds uses recorded against that batch; every matching record is searched, with no cap). There is no Status filter. **Apply** runs the filter; **Clear all** appears when any filter is set. Filters and sort live in the address.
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
| Work | `ResourceUse.context_type`, `.context_id` | Text or link | — | The sample reference for sample work (links to its lot); for an analytical test its label, lot number and sample reference (links to the test); for a test of a stability pull the label, the study's lot number and "stability pull <pull>" in place of the sample; for a QC batch "QC batch <number>" (links to the batch). Only these recognized context types are resolved, and any other type (or an unresolvable ID) is shown unchanged as its raw context type and ID; so is a recognized type whose ID is not a plain record number, such as one with a leading zero, a non-ASCII digit or an oversized value, for example `external.batch EXT-9` |
| Activity | `ResourceUse.activity` | Text | — | Method or activity the analyst was qualified for |
| Test | `ResourceUse.test_code` | Text | — | Test code, if given |
| By | `ResourceUse.used_by` | User | — | The analyst who recorded it |

## Rules and hidden logic

- **Order**: Used, newest first, by default; only Used is sortable. Ties break on record number. Unknown sort keys fall back to the default.
- Rows are written by the use gate and by result entry in the testing module (which records the use in its own transaction). They cannot be edited or deleted (database guard). A use records the evidence relied on, but this list does not display it.
- Refused attempts are not listed here; they are audit events.
- An operator can preserve every equipment use with `archive_records --laboratory --equipment-uses`. The archive keeps the work type and ID, who used the equipment, when and the evidence of eligibility. Reagent use rows stay outside this selection.

## Related pages

- [Equipment](/laboratory/equipment/)
- [Reagents and standards](/laboratory/reagents/)
