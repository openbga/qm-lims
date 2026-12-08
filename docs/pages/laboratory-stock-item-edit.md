---
title: Edit stock item
urls: laboratory:stock_item_edit
views: laboratory.stock_item_views.stock_item_edit
templates: ops/form.html
models: laboratory.StockItem, core.AuditEvent
reviewed: 2026-12-08
summary: Change the name, unit, reorder level, catalogue number or note of a stock item, with the reason. The code and kind never change. Analyst and quality roles only.
---

## Common tasks
### Change the reorder level
1. Enter the new level in [[Reorder level]], or empty it to remove the level.
2. Give the [[Reason for the change]] and select [[Save changes]].
### Change the name, catalogue number or note
1. Edit [[Name]], [[Catalogue number]] or [[Note]].
2. Give the [[Reason for the change]] and select [[Save changes]].
### Leave without saving
1. Select [[Cancel]] to return to the stock item. Nothing changes.
## Good to know
- The unit can change only while no lot names the item. A reagent lot or a consumable lot naming it locks the unit.
- The code and kind do not appear: they never change.
- If someone else changed the item since you opened the page, the save is refused. Reopen the item and try again.
- Saving without a change is refused.

## Purpose

Correct a stock item's name, unit, reorder level, catalogue number or note, keeping the previous values in the audit history.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority.
- The page opens in a form dialog over the stock item; the page itself is the fallback without JavaScript.

## Layout

- Breadcrumbs (Laboratory, Stock items, the item's code, Edit), title "Edit stock item CODE", the introduction "Change the name, unit, reorder level, catalogue number or note of CODE, with the reason. Its code and kind do not change, and its unit only while no lot names it. Planning lists the item to reorder once what is in stock across its lots is at or below the reorder level.", the form in one panel, and a **Cancel** / **Save changes** row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Save changes** | Always | Analyst, Quality | Saves and opens the item with "Stock item CODE changed."; refusals appear on the form and your entries are kept (status 422) |
| **Cancel** | Always | Analyst, Quality | Returns to the stock item without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Name | `StockItem.name` | Text, max 160 | Yes | The item's name |
| Unit the stock is added up in | `StockItem.unit` | Choice of the stock units | Yes | Disabled once a lot names the item: "Lots name this stock item: its unit no longer changes." |
| Reorder level | `StockItem.reorder_level` | Decimal above zero | No | While the unit may change: "In the unit chosen above: planning lists the item once this much or less is in stock across its lots. Leave empty for no reminder." Once a lot names the item, shown with the item's unit beside it: "In the item's unit: …" |
| Catalogue number | `StockItem.catalogue_number` | Text, max 120 | No | The supplier's catalogue or article number |
| Note | `StockItem.note` | Text, max 2000 | No | For example the usual supplier or pack size |
| Reason for the change | `AuditEvent.reason` | Text, max 2000 | Yes | Kept with the audit event |
| Expected revision (hidden) | `StockItem.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Refusals**: "This stock item changed since you opened it. Review it and try again."; "Nothing was changed."; "Lots name this stock item: its unit no longer changes." (a reagent lot or a consumable lot; also when a lot named the item after the page offered its unit, so the unit chosen is never dropped silently); "The reorder level is above zero."; "Give the reason for the change."
- **Effect**: in one transaction the changed values are stored, the revision rises by 1 and the audit event `stock_item.changed` is written with the item before and after and your reason. The database also refuses a change of code or kind and any change that does not advance the revision.
- Spaces around text values are removed. The item is locked while it is saved, so two changes at once wait for each other.

## Related pages

- Stock item record (Cancel and success return here)
- [Stock items](/laboratory/stock-items/)
