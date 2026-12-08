---
title: New consumable lot
urls: laboratory:consumable_new
views: laboratory.consumable_views.consumable_new
templates: ops/form.html
models: laboratory.ConsumableLot, laboratory.ConsumableStockEntry, laboratory.StockItem, core.AuditEvent
reviewed: 2026-12-08
summary: Record a lot of a consumable received into stock, with the quantity, supplier lot and expiry date. It needs no release. Analyst and quality roles only.
---

## Common tasks
### Record a lot that arrived
1. Choose the [[Consumable]], enter the [[Quantity received]], choose its [[Unit]] and check [[Received on]].
2. Enter the [[Expiry date]] and [[Supplier lot]] from the packaging, when it has them.
3. Select [[Record lot]]. The lot's record opens.
### Start from the consumable
1. On the consumable's stock item record select [[New consumable lot]]. The form opens with the consumable and its unit filled in.
### Leave without recording
1. Select [[Cancel]] to return to the Consumables list. Nothing is saved.
## Good to know
- The consumable must exist as a stock item of the consumable kind first. Add it under Stock items.
- The lot is numbered from the consumable's code, for example CN-TIP-1, then CN-TIP-2. Numbers are not reused.
- The quantity is counted in the unit you choose here. It must be of the kind (mass, volume or units) the consumable is added up in.
- A lot is used up to its expiry date. After it the lot is not used; write it off.

## Purpose

Records a lot of a consumable received into stock, so that its use, count and expiry are kept and what is left is added up against the consumable's reorder level.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority.
- The page opens in a form dialog over the list; the page itself is the fallback without JavaScript.

## Layout

- Breadcrumbs (Laboratory, Consumables, New consumable lot), title "New consumable lot", the introduction "Record a lot of a consumable received into stock: a delivery, or each supplier lot of it. It is numbered among the consumable's lots and needs no release. What is left of it is added up with the consumable's other lots against its reorder level until its expiry date.", the form in one panel, and a **Cancel** / **Record lot** row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record lot** | Always | Analyst, Quality | Records the lot, shows "Lot IDENTIFIER recorded in stock." and opens its record; refusals appear on the form and your entries are kept (status 422) |
| **Cancel** | Always | Analyst, Quality | Returns to Consumables without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Consumable | `ConsumableLot.item` | Search of consumable stock items | Yes | "A stock item of the consumable kind. Add it under Stock items first." Starts filled when opened from the item |
| Quantity received | `ConsumableStockEntry.change` | Decimal above zero, up to 16 digits with 6 decimals | Yes | "Everything received of this lot, for example 10 boxes of 100 vials as 1000 units." |
| Unit | `ConsumableStockEntry.unit` | Choice of the stock units (mg, g, kg, µL, mL, L, units); empty ("Choose the unit") unless the form was opened from the consumable, which fills in its unit | Yes | Of the kind the consumable is added up in. The lot's stock is counted in this unit |
| Received on | `ConsumableLot.received_on` | Date | Yes | Starts as today |
| Expiry date | `ConsumableLot.expiry_date` | Date | No | "From the packaging, when it has one. The lot is not used after it." |
| Supplier lot | `ConsumableLot.lot_number` | Text, max 80 | No | The lot number on the packaging |
| Supplier | `ConsumableLot.supplier` | Text, max 200 | No | Who supplied it |
| Where it is kept | `ConsumableLot.location` | Text, max 160 | No | For example the store room, a cupboard or a shelf |
| Note | `ConsumableLot.note` | Text, max 2000 | No | For example the order or delivery note number |

## Rules and hidden logic

- **Refusals**: "The quantity received is above zero."; "The lot is received today or earlier."; "The expiry date is not before the receipt."; "Choose the unit from the list."; "Stock item X is not a consumable: record its lots as reagents."; "Stock item X is added up in mL: count the lot's stock in µL, mL or L." (a unit of another kind); "A quantity has at most 10 digits before the decimal point and 6 after it."
- **Identifier**: the item's code, a hyphen and the next number among the item's lots.
- **Effect**: in one transaction the lot and its first stock entry, kind Received, are stored, and the audit event `consumable.received` is written with the lot and the entry. The item is locked meanwhile, so two lots recorded at once get different numbers. No signature applies and no release is needed.
- Spaces around text values are removed.
- Not enforced by this page: nothing checks the supplier or the packaging details.

## Related pages

- [Consumables](/laboratory/consumables/)
- Stock item record (starts a lot with its item named)
- Consumable lot record (opens after saving)
