---
title: Consumables
urls: laboratory:consumable_list
views: laboratory.consumable_views.consumable_list
templates: ops/list.html
models: laboratory.ConsumableLot, laboratory.ConsumableStockEntry, laboratory.StockItem
reviewed: 2026-12-14
summary: The lots of consumables received into stock, such as vials, filters, pipette tips and swabs, with what is left of each and its expiry date. Find a lot, see what expires or record a new lot.
---

## Common tasks
### Find a lot
1. Type a lot, consumable code or name, supplier lot or supplier in [[Search]] and select [[Apply]].
2. Select the lot to open its record.
### See what has expired
1. Choose [[Past the expiry date, not written off]] in [[Status]] and select [[Apply]].
2. Open a lot and write off what is left of it.
### Record a lot that arrived
1. Select [[New consumable lot]]. It shows to the analyst and quality roles.
2. Fill in the form on that page and select [[Record lot]].
## Good to know
- A lot past its expiry date is not used. Its quantity is shown in red until someone writes it off.
- A lot needs no release. It counts toward the consumable's stock as soon as it is recorded.
- A lot with no expiry date never expires and is never listed as expiring.
- Used up and written off lots stay in the list. Choose [[Used up or written off]] in [[Status]] to see them.

## Purpose

Register of the lots of consumables the laboratory keeps in stock, with what is left of each, so that expired lots are found and written off.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- **New consumable lot** is shown to Analyst and Quality; the server refuses everyone else with 403.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action button. Admin plus a role that records keeps that role's actions.

## Layout

- **Section tabs**: Overview, Equipment, Calibrations, Qualifications, Training, Reagents and standards, Stock items, Consumables, Contract laboratories, Resource use. The current page is highlighted.
- **Header**: title "Consumables" and a **New consumable lot** button for Analyst and Quality. The introduction: "The lots of consumables received into stock, such as vials, filters, pipette tips and swabs, with what is left of each. A lot past its expiry date is not used: write off what is left of it."
- **Toolbar**: **Search** and **Status** (All, In stock (not past the expiry date), Expiring within 30 days, Past the expiry date, not written off, Used up or written off), with **Apply** and **Clear all**. Filters and sort live in the address.
- **Table**: Lot (identifier, linking to the record, with the consumable's name under it), Supplier lot, Received, Expiry date, In stock, State. Sort by Lot (default), Received or Expiry date.
- **Footer**: "Showing x–y of N", rows per page and a pager.
- **Empty state**: "No records yet": "Add the consumables you keep as stock items of the consumable kind, then record each lot as it is received." with **New consumable lot** for Analyst and Quality.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New consumable lot** | Your role can record | Analyst, Quality | Opens the New consumable lot form |
| Lot link | Always | Any reader | Opens the consumable lot record |
| **Apply** / **Clear all** | Always / when a filter is set | Any reader | Reloads the list with or without the filter |
| Column headers, pager | Always | Any reader | Sorts or pages over the whole list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, max 100 | No | Matches the lot identifier, the consumable's code or name, the supplier lot or the supplier, case-insensitive "contains" |
| Status | — | Choice | No | Filters by the lot's standing; see the rules below |
| Lot | `ConsumableLot.identifier` | Text | — | The consumable's code and a number, for example `CN-TIP-1`, with the consumable's name under it |
| Supplier lot | `ConsumableLot.lot_number` | Text | — | The lot number on the packaging |
| Received | `ConsumableLot.received_on` | Date | — | The day the lot was received |
| Expiry date | `ConsumableLot.expiry_date` | Date | — | Blank when the lot has none |
| In stock | `ConsumableStockEntry.balance`, `.unit` | Decimal with unit | — | What is left; blank for a lot used up. Shown in red with the label Expired once past the expiry date |
| State | — | Status label | — | Written off, Used up, Expired, Expiring soon or In stock |

## Rules and hidden logic

- Receipt and expiry dates use the laboratory’s date format. Lots without an expiry date still show a dash in that column.
- **Status filter**: "In stock" is a lot not used up with no expiry date or one not yet passed. "Expiring within 30 days" is a lot not used up whose expiry date is today to 30 days ahead. "Past the expiry date, not written off" is a lot not used up whose expiry date has passed. "Used up or written off" is every lot recorded as used up.
- **State label**: Written off when the last entry is a write-off, Used up otherwise once nothing is left, Expired past the expiry date, Expiring soon within 30 days of it, else In stock.
- **Order**: by lot unless you sort: the consumable's code, then the lot's number, so CN-TIP-2 comes before CN-TIP-10. Unknown sort keys fall back to the default.
- Not enforced by this page: nothing is written off automatically. An expired lot stays listed until someone writes it off.

## Related pages

- [Laboratory operations](/laboratory/)
- [Stock items](/laboratory/stock-items/)
- New consumable lot
- Consumable lot record
- [Reminders](/planning/reminders/)
