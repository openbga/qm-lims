---
title: Consumable lot record
urls: laboratory:consumable_detail
views: laboratory.consumable_views.consumable_detail
templates: ops/record.html
models: laboratory.ConsumableLot, laboratory.ConsumableStockEntry, laboratory.StockItem, core.AuditEvent
reviewed: 2026-12-14
summary: One lot of a consumable: its expiry date, what is left, where it came from and every stock entry. Record a use or a stock count, or write off what is left.
---

## Common tasks
### Record a quantity used
1. Select [[Record use]]. It shows for a lot not used up and not past its expiry date.
2. Fill in the form. The lot's [[Stock]] then shows the new entry.
### Count what is on the shelf
1. Under [[More]] select [[Record stock count]].
2. Enter what you found and why you counted. What you found becomes what is left.
### Write off an expired or damaged lot
1. Select [[Write off]] (under [[More]] while the lot is not expired). It shows to the analyst and quality roles.
2. Give the reason and confirm. What is left becomes zero.
## Good to know
- A lot past its expiry date has no [[Record use]] button, and the server refuses a use. Write off what is left.
- Using or counting down to zero, or writing off, records the lot used up. A lot used up takes no more entries.
- The Stock list is append-only: a wrong entry is followed by a stock count or a write-off, never edited.
- Only the latest 50 stock entries are listed. The audit history below keeps every event.

## Purpose

One lot of a consumable received into stock: what is left of it, its expiry, its origin and the history of every change to its quantity.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- **Record use** and **Record stock count** are shown to Analyst, Reviewer and Quality. **Write off** is shown to Analyst and Quality. The server checks again.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action buttons, and the server refuses every action (403).

## Layout

- **Header**: breadcrumbs (Consumables, the lot), the lot identifier, the consumable's name as title, a state label (Written off, Used up, Expired, Expiring soon or In stock) and the action buttons. **Record use** is the main button while it shows; for an expired lot its place says "Past its expiry date: the lot is not used. Write off what is left." **Write off** is the main button for an expired lot and otherwise sits under **More** in the danger style, beside **Record stock count**.
- **Details**: Expiry date ("None" when it has none; labelled Expired in the danger tone or Expiring soon in the warning tone), In stock (only for a lot not used up), Consumable (the item code linking to its record, with its name), Supplier lot, Supplier, Received, Where it is kept, Note, Used up (when and by whom, once used up), Recorded by, Recorded and Revision. A fact with no value shows a dash.
- **Stock**: Recorded, Entry (Received, Stock count, Used or Written off), Change (with + or −), Left, Why, As given and By. Newest first. Empty: "No stock entry is recorded."
- **Signatures** and **History**: the audit events of this lot with reasons and actors.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record use** | The lot is not used up and not past its expiry date | Analyst, Reviewer, Quality | Opens the Record use form |
| **Write off** | The lot is not used up | Analyst, Quality | Opens the Write off form |
| **Record stock count** | The lot is not used up | Analyst, Reviewer, Quality | Opens the Record stock count form |
| Consumable link | Always | Any reader | Opens the stock item record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Expiry date | `ConsumableLot.expiry_date` | Date | — | From the packaging |
| In stock | `ConsumableStockEntry.balance`, `.unit` | Decimal with unit | — | The balance of the latest entry |
| Consumable | `ConsumableLot.item` | Stock item | — | The item the lot belongs to |
| Supplier lot, Supplier, Where it is kept, Note | `ConsumableLot.lot_number`, `.supplier`, `.location`, `.note` | Text | — | As recorded |
| Received | `ConsumableLot.received_on` | Date | — | The day the lot was received |
| Used up | `ConsumableLot.used_up_at`, `.used_up_by` | Time with zone, user | — | Shown once nothing is left |
| Recorded by / Recorded | `ConsumableLot.recorded_by`, `.recorded_at` | User, time | — | Who recorded the lot and when |
| Revision | `ConsumableLot.revision` | Integer | — | Rises by 1 when the lot is recorded used up |
| Stock entry | `ConsumableStockEntry` | Row | — | Kind, change, balance after it, the reason, the quantity as given and who recorded it |

## Rules and hidden logic

- Receipt and expiry dates use the laboratory’s date format. Stock entries keep their original quantities and timestamps.
- **Standing**: Written off when the lot is used up and its last entry is a write-off; Used up when used up otherwise; Expired once past the expiry date; Expiring soon within 30 days of it; else In stock. Expiry is by the calendar day.
- **Offered actions**: Record use needs a lot not used up and not expired; the Record use page of an expired lot returns here with the expiry message. For a lot used up the use, count and write-off pages return here with "The lot is recorded as used up: nothing is left in stock."
- **Stock entries**: the first is the quantity received; each later entry follows the previous one, in the same unit. They are append-only: the database refuses any change or deletion.
- **Stock list**: at most 50 entries, with "The latest 50 of N entries, newest first." when there are more.
- History shows `consumable.received`, `.used`, `.counted`, `.written_off` and `.used_up`. An unknown ID returns 404.

## Related pages

- [Consumables](/laboratory/consumables/)
- Record use, Record stock count, Write off
- Stock item record (from the Consumable link)
