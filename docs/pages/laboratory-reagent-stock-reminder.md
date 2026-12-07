---
title: Change stock reminder of a reagent lot
urls: laboratory:reagent_stock_reminder
views: laboratory.stock_views.reagent_stock_reminder
templates: ops/form.html
models: laboratory.ReagentLot, laboratory.StockEntry
reviewed: 2026-12-07
summary: Set, change or remove the level at which Reminders list a counted lot as low in stock, in the unit its stock is counted in.
---

## Common tasks
### Set or change the reminder level
1. Enter the amount in [[Remind when this much is left]]. The lot is listed once this much or less is left.
2. Add a [[Reason]] if useful, then select [[Save reminder]].
### Remove the reminder
1. Empty [[Remind when this much is left]] and select [[Save reminder]].
### Leave without saving
1. Select [[Cancel]] to return to the lot record. Nothing changes.
## Good to know
- The level is in the unit the stock is counted in. A lot not yet counted has none; record a stock count first.
- A lot at or below its level shows Low in stock on its record and in the list, and appears on Reminders as Low stock, dated today.
- Saving the level it already has is refused. The change adds a revision to the lot and is audited.
- A rejected or used-up lot has no reminder to change, and is not listed as low.
## Purpose

Say when planning should remind the laboratory to reorder or prepare a lot, as a level of what is left.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority.
- The lot record offers **Change stock reminder**, under **More**, on a lot whose stock is counted and that is neither rejected nor used up; the server checks again on save.
- The page opens in a small form dialog over the lot record; the page itself is the fallback without JavaScript.

## Layout

- Breadcrumbs (Reagents and standards, the lot, Change stock reminder), title "Change stock reminder of LOT", the introduction "Planning's reminders list LOT (NAME) once this much or less is left, in the unit its stock is counted in." followed by what is left (or that the stock is not counted).
- The form in one panel and a **Cancel** / **Save reminder** row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Save reminder** | Always | Analyst, Quality; others receive 403 | Saves and opens the lot record with "Stock reminder set at X." or "Stock reminder removed."; refusals appear as an error summary and your entries are kept (status 422) |
| **Cancel** | Always | Any | Returns to the lot record without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Remind when this much is left | `ReagentLot.stock_reminder` | Decimal above zero, up to 22 digits with 9 decimals | No | "Planning lists the lot once this much or less is left. Leave empty for no reminder." Starts as the current level |
| Reason | `AuditEvent.reason` | Text, max 2000 | No | Kept with the audit event |
| Expected revision (hidden) | `ReagentLot.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Refusals**: "The reminder level is above zero." (form) and "The stock reminder level is above zero." (server); "This lot changed since you opened it. Review it and try again."; "The lot is rejected: its stock is no longer counted."; "The lot is recorded as used up: nothing is left in stock."; "The stock of this lot is not counted yet: record a stock count to start counting it."; "The lot already has this stock reminder level."
- **Effect**: in one transaction the level is stored, the revision rises by 1 and the audit event `reagent.stock_reminder` is written with the lot before and after and your reason. The database refuses a level of zero or less.
- **Low in stock**: a lot is low when its latest balance is at or below its level and it is neither rejected nor used up. There is no unit conversion: the level is in the stock's unit.
- Not enforced by this page: nothing is sent or ordered; Reminders only lists the lot.

## Related pages

- Reagent lot record (Cancel and success return here)
- [Reminders](/planning/reminders/)
- Record stock count
