---
title: Stock item record
urls: laboratory:stock_item_detail
views: laboratory.stock_item_views.stock_item_detail
templates: ops/record.html
models: laboratory.StockItem, laboratory.ReagentLot, laboratory.StockEntry, laboratory.ConsumableLot, core.AuditEvent
reviewed: 2026-12-14
summary: One stock item: what is in stock across its lots, its reorder level, and its lots with why each is or is not added up. Edit it or start a new lot of it, or of a consumable a new consumable lot.
---

## Common tasks
### See what is in stock
1. Read [[In stock]] and [[Reorder level]] in the details. At or below the level it shows the warning label Reorder.
2. In [[Lots]], read [[Added up]] to see why each lot is or is not counted.
### Record the lot that arrives
1. Select [[New lot]] ([[New prepared solution]] for a prepared solution item, [[New consumable lot]] for a consumable). It shows to the analyst and quality roles.
2. Fill in the form, which starts with the item named. The lot is then added up here.
### Change the reorder level or details
1. Select [[Edit stock item]]. It shows to the analyst and quality roles.
2. Change the fields, give a reason and save.
## Good to know
- In stock adds up released lots and lots awaiting release that are counted and within their last day of use, in the item's unit. A consumable adds up lots not used up and not past their expiry date.
- Lots not added shows only when a lot was left out, with how many and why: not counted, past the last day of use (expiry date for a consumable), in a unit of another kind, or failed a check in use.
- The item is never deleted, and its code and kind never change.
- The list shows at most 50 lots: lots neither rejected nor used up first, then the others, latest received first.

## Purpose

One stock item: what is in stock of it across its lots, set against its reorder level, and its lots: the reagent lots that name it or the consumable lots recorded from it.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- **Edit stock item**, **New lot**, **New prepared solution** and **New consumable lot** are shown to Analyst and Quality; the server checks again.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action buttons, and the server refuses every action (403).

## Layout

- **Header**: breadcrumbs, title (the name), the code and a state label: "No reorder level" (neutral), "Reorder" (warning) or "In stock" (success), and the action buttons.
- **Details**: In stock (the warning label Reorder with the quantity when at or below the level), Reorder level ("None" when not set), Kind, Unit, Lots not added (only when some lot was left out), Catalogue number, Note, Added by, Added and Revision. A fact with no value is not shown.
- **Lots**: Lot (identifier, linking to the lot, with the batch number, or the supplier lot of a consumable, under it), Last day of use (Expiry date for a consumable), In stock (what is left of a counted lot that is neither rejected nor used up, even when it is not added up), Added up, State (the lot's own state label). Above it: "In stock adds up what is left of the item's lots neither rejected nor used up and within their last day of use: the released lots and the lots awaiting release.", and "Showing x of N lots." when there are more than 50. For a consumable the note reads "In stock adds up what is left of the consumable's lots not used up and not past their expiry date." Empty: "No lot names this stock item. Name it when you record a lot, or from the lot's page.", or for a consumable "No lot of this consumable is recorded. Record each lot as it is received."
- **Signatures** and **History**: the audit events of this item with reasons and actors.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Edit stock item** | Your role can record | Analyst, Quality | Opens the Edit stock item form |
| **New lot** / **New prepared solution** / **New consumable lot** | Your role can record. The second for a prepared solution item, the third for a consumable | Analyst, Quality | Opens New reagent lot, New prepared solution or New consumable lot, with this item named |
| Lot link | A lot names the item | Any reader | Opens the reagent lot record, or the consumable lot record for a consumable |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| In stock | `StockEntry.balance`, `.unit` | Decimal with the item's unit | — | Released lots plus lots awaiting release that are added up, shown as "X (Y released, Z awaiting release)" when both exist |
| Reorder level | `StockItem.reorder_level` | Decimal with the item's unit | — | At or below it the item is listed to reorder |
| Kind, Unit | `StockItem.kind`, `.unit` | Text | — | As added. The unit is the one the stock is added up in |
| Lots not added | `ReagentLot` | Text | — | "N not counted; N past the last day of use; N counted in a unit of another kind; N failed a check in use" |
| Catalogue number, Note | `StockItem.catalogue_number`, `.note` | Text | — | As entered |
| Added by / Added | `StockItem.recorded_by`, `.recorded_at` | User, time with zone | — | Who added the item and when |
| Revision | `StockItem.revision` | Integer | — | Rises by 1 with each change |
| Expiry date / Last day of use | `ConsumableLot.expiry_date`, `ReagentLot.last_use_on` | Date | — | The Lots table shows expiry for consumables and the last day of use for other lots |
| Added up | — | Label | — | "Released" or "Awaiting release" (added; "In stock" for a consumable lot), "Not added: its stock is not counted", "Not added: past its last day of use" ("Not added: past its expiry date" for a consumable), "Not added: it failed a check of it in use" (a culture medium with a failed check of it in use in force), "Not added: counted in a unit of another kind"; blank for a rejected or used-up lot |

## Rules and hidden logic

- Lot expiry dates and last days of use follow the laboratory’s date format. The display choice leaves stock totals and units unchanged.
- **Consumable**: its lots not used up and not past their expiry date are added up, whatever their release, since they need none; each is already counted in a unit of the item's kind. A lot written off or used up is not added.
- **Added up**: only lots neither rejected nor used up, released or awaiting release, counted, within their last day of use today, not a culture medium with a failed check of it in use in force, and counted in a unit of the item's kind. The reasons are checked in that order. Quantities are converted exactly to the item's unit. A lot rejected later writes its stock off.
- **Reorder**: a reorder level is set and In stock is at or below it. This is a product choice, not a rule taken from a source.
- **Lots list**: lots neither rejected nor used up first, then the rest, each latest received first, up to 50.
- History shows `stock_item.added` and `stock_item.changed`; a lot's naming of the item is audited on the lot (`reagent.stock_item`). An unknown ID returns 404.

## Related pages

- [Stock items](/laboratory/stock-items/)
- Edit stock item, New reagent lot, New prepared solution, New consumable lot
- Reagent lot record, Consumable lot record (from a Lot link)
- [Reminders](/planning/reminders/)
