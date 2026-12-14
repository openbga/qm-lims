---
title: Reagents and standards
urls: laboratory:reagent_list
views: laboratory.views.reagent_list
templates: ops/list.html
models: laboratory.ReagentLot, laboratory.StockEntry, laboratory.GrowthPromotionCheck
reviewed: 2026-12-14
summary: Reagent, reference standard and prepared solution lots with their state and last day of use. Find a lot, open its record, record a new lot or record a prepared solution.
---

## Common tasks
### Find a lot
1. Type an identifier, name or supplier lot in [[Search]].
2. To narrow by state, choose one in [[Status]], for example [[Awaiting release]], [[Low in stock (at or below its reminder level)]] or [[Requalification awaiting approval]].
3. Select [[Apply]], then select an identifier to open the lot.
### Find expired lots that still have stock to clear
1. Choose [[Past last day of use, stock left]] in [[Status]] and select [[Apply]].
2. Open each lot and record what happened to what is left, for example [[Used up]] or a stock count.
### Record a new lot
1. Select [[New reagent lot]] for a received reagent or reference standard. It shows for the analyst and quality roles.
2. Fill in the form on that page. The lot cannot be used until a different reviewer releases it.
### Record a prepared solution
1. Select [[New prepared solution]], beside [[New reagent lot]].
2. List the lots used with the quantity taken. The solution cannot be used until a different reviewer releases it.
### See every lot again
1. Select [[Clear all]] to remove the search and the status.
## Good to know
- The state shown looks at this lot only. A solution prepared from a rejected or expired lot can still show Released here, but it is refused when used.
- The last day of use is the expiry date, or the end of the in-use period after opening when that comes first, or the day an approved requalification set. It is inclusive.
- Released for use leaves out lots past their last day of use, used-up lots and media that failed a check in use. Each has its own Status choice.
- Search does not cover the supplier name.
- In stock is empty for a lot not counted, rejected or used up. Past last day of use, stock left lists only lots counted above zero, so a lot never counted is not in it.

## Purpose

Reagent, reference-standard and prepared-solution lots with provenance, independent release, opening, in-use periods, the last day of use and what is left in stock.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- Reading is allowed for these roles; the New control is hidden from roles that cannot use it and the server refuses them with 403.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action buttons, and the server refuses every action (403). Admin plus a laboratory role keeps that role's actions; independence rules (no self-review) apply to everyone.

## Layout

- **Section tabs**: Overview, Equipment, Calibrations, Qualifications, Training, Reagents and standards, Stock items, Consumables, Contract laboratories, Resource use. These links stay in one row above the header. Scroll sideways when space is limited; the current page is highlighted and brought into view. Anyone who can read Laboratory operations can use every section link.
- **Header**: title, a secondary **New prepared solution** button and the primary **New reagent lot** button, both for Analyst, Quality. The introduction is below the title and action row.
- **Toolbar**: **Search** (identifier, name or supplier lot; case-insensitive "contains") and **Status** (All, Awaiting release, Awaiting my release, Released for use, Expiring within 30 days, Released but expired, Past last day of use, stock left, Used up, Rejected, Low in stock (at or below its reminder level), Requalification awaiting approval, Culture medium awaiting a passing growth-promotion check, Culture medium that failed a check of it in use). **Apply** runs the filter; **Clear all** appears when any filter is set. Filters and sort live in the address.
- **Table**: Identifier (links to the record, with the name under it), Kind, Supplier lot, Last day of use, In stock, State. Sort by Identifier (default) or Last day of use; In stock is not sortable. Sortable headers toggle ascending/descending.
- **Footer**: "Showing x–y of N", **Rows per page** (25, 50, 100) and a pager.
- **Empty states**: "No records yet" ("Record a received reagent or standard lot, or a prepared solution.", with **New reagent lot** for roles that can record); "Nothing matches these filters" with **Clear filters**; "These filters cannot be applied" for an invalid filter value.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New prepared solution** | Your role can create it | Analyst, Quality | Opens the New prepared solution form |
| **New reagent lot** | Your role can create it | Analyst, Quality | Opens the New reagent lot form |
| **Apply** / **Clear all** | Always / when a filter is set | Any reader | Reloads the list with or without the filter |
| Column headers, pager, **Show** | Always | Any reader | Sorts, pages or changes rows per page over the whole list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Status | — | Choice | No | Awaiting release and Rejected match the stored state. Awaiting my release: lots awaiting release that you did not record, open, attach a certificate file to, standardize, record a growth-promotion check of, or set such a check aside on (reviewer role only; others see no rows). Released for use: released, not used up and not past its last day of use. Expiring within 30 days: released, not used up, last day of use from today to 30 days ahead. Released but expired: released, not used up and past its last day of use. These three leave out a culture medium with a failed check of it in use in force. Past last day of use, stock left: released, not used up and past its last day of use, a culture medium that failed a check in use included, whose latest stock balance is above zero. Used up: released and recorded as used up. Low in stock: lots neither rejected nor used up with a reminder level whose latest stock balance is at or below it. Requalification awaiting approval: lots with a recorded requalification that is not yet approved or withdrawn, whatever their state. Culture medium awaiting a passing growth-promotion check: culture media awaiting release that have no passing check in force with a result of a test organism (sterility alone does not count) or have a failed one in force. Culture medium that failed a check of it in use: released culture media, not used up, with a failed check of the medium in use in force, whatever their dates |
| Identifier / Name / Kind / Supplier lot | `ReagentLot.identifier`, `.name`, `.kind`, `.lot_number` | Text; Reagent, Reference standard or Prepared solution | — | Identity; the identifier links to the record. A prepared solution's batch number is shown under Supplier lot |
| Last day of use | `ReagentLot.last_use_on` | Date, inclusive | — | Last day the lot may be used: the expiry date, or the end of the in-use period when that comes first; after an approved requalification, the requalified day (see the lot record) |
| In stock | `StockEntry.balance`, `.unit` | Decimal with unit | — | The latest stock balance, in the unit the stock is counted in; "Low in stock" (warning) with the quantity under it when at or below `ReagentLot.stock_reminder`. Empty for a lot not counted, rejected or used up |
| State | `ReagentLot.state`, `.used_up_at`, `.last_use_on`, `GrowthPromotionCheck.passed` | Label | — | Rejected, Awaiting release, Used up, Failed in use (a culture medium with a failed check of it in use in force), Expired, Expiring soon (within 30 days) or Released, checked in that order |

## Rules and hidden logic

- The last day of use follows the laboratory’s date format, as in Reminders. Stock quantities keep their units.
- **Order**: Identifier by default; ties break on record number. Unknown sort keys fall back to the default. The page answers GET only.
- The State label looks at this lot only. It does not show a rejected, unreleased or expired lot a solution was prepared from, nor a future receipt date, a missing opening or a missing standardization; the gate below does.
- The last day of use is inclusive. A lot is usable only when released, not rejected, not used up, opened where it has an in-use period, not past its last day of use, not dated in the future, and not a volumetric solution without a standardization, and not a culture medium without a passing growth-promotion check or with a failed check of it in use in force, and not prepared (from any of its lots, directly or through earlier preparations) from a rejected, unreleased or expired lot (past its last day of use). A lot used up later does not stop a solution already prepared from it.
- **Past last day of use, stock left** (Status `expired_stock`) lists the lots released, not used up and past their last day of use whose latest stock entry leaves more than zero, the same lots the quality dashboard counts. Unlike Released but expired it keeps a culture medium with a failed check of it in use in force: its stock is past its last day all the same, and its row still shows Failed in use. A lot whose stock was never counted has no stock recorded and is left out. Assumption: a lot never counted is not shown as stock left, since nothing records what is left of it.
- **Awaiting my release** (Status `mine`) keeps the lots awaiting release that you may release by the independence rule: you did not record, open, attach a certificate file to, standardize, record a growth-promotion check of, or set such a check aside on. A lot that is expired or lacks a passing growth-promotion check refuses everyone and still counts. Only holders of the reviewer role get rows; anyone else sees none.

## Related pages

- [Resource use](/laboratory/uses/)
- Reagent lot record
