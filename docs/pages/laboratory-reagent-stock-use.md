---
title: Record use of a reagent lot
urls: laboratory:reagent_stock_use
views: laboratory.stock_views.reagent_stock_use
templates: ops/form.html
models: laboratory.ReagentLot, laboratory.StockEntry
reviewed: 2026-12-09
summary: Take a quantity out of the counted stock of a released reagent, standard or prepared solution lot, with what it was used for. Using the last of it records the lot used up.
---

## Common tasks
### Record a quantity used
1. Enter the amount in [[Quantity used]] and check its unit; it starts as the unit the stock is counted in.
2. Say in [[What it was used for]] which test, batch or preparation took it, then select [[Record use]].
3. The lot record opens with the new entry in [[Stock]] and the quantity left.
### Use a different unit
1. Choose a unit of the same kind as the stock (mass, volume or units). It is converted exactly and the entry keeps the quantity as given.
### Leave without recording
1. Select [[Cancel]] to return to the lot record. Nothing changes.
## Good to know
- Only a counted lot can be used here. Until its stock is counted the page refuses; record a stock count first.
- Using more than is left is refused. Record a stock count first if more is there.
- Using the last of a released lot records it used up in the same step, with an audit event of its own.
- This records stock only. The lot's use in a test is recorded with the test's results. A recorded quantity does count as a use: the lot is then rejected only by quality, with a signature.
## Purpose

Reduce what is left of a lot by a quantity used, and keep who took it, when, and for what.

## Who can use it

- Sign-in required. Roles: Analyst, Reviewer or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority.
- The lot record offers **Record use** only on a released lot whose stock is counted, that is not used up and that is fit for use now. The server checks again on save.
- The page opens in the shared form dialog over the lot record; the page itself is the fallback without JavaScript.

## Layout

- Breadcrumbs (Reagents and standards, the lot, Record use), title "Record use of LOT", the introduction "Record a quantity of LOT (NAME, lot NUMBER) taken out of stock, with what it was used for." followed by what is left ("12.5 mL is left in stock." or "The stock of this lot is not counted yet: record a stock count to start counting it.") and "The lot is released and fit for use now; a quantity given in another unit of the same kind is converted, and using the last of it records the lot used up. This records stock only: the lot's use in a test is recorded with the test's results."
- The form in one panel and a **Cancel** / **Record use** row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record use** | Always | Analyst, Reviewer, Quality; others receive 403 | Saves and opens the lot record with "Use recorded; X left." and, when nothing is left, " Nothing is left: the lot is recorded as used up."; refusals appear as an error summary and your entries are kept (status 422) |
| **Cancel** | Always | Any | Returns to the lot record without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Quantity used | `StockEntry.entered_quantity` | Decimal above zero, up to 16 digits with 6 decimals | Yes | The amount taken out. "The quantity used is above zero." otherwise |
| Unit | `StockEntry.entered_unit` | Choice | Yes | Starts as the unit the stock is counted in; offers the units of the same kind (mass: µg, mg, g, kg; volume: µL, mL, L; or units). Every unit is offered while the stock is not counted, but the page refuses then |
| What it was used for | `StockEntry.note` | Text, max 2000 | Yes | For example the test, the batch of tests or the preparation it was used for |

## Rules and hidden logic

- **Refusals, in the order the server checks them**: "Say what the quantity was used for."; "The quantity used is above zero."; "The lot is rejected: its stock is no longer counted."; "The lot is recorded as used up: nothing is left in stock."; "A lot awaiting release is not used: its release comes first."; "Lot X is not fit for use now." followed by the reasons (not released by now, not opened, past its last day of use, not standardized, a failed check of it in use not set aside: "A check of it in use, read on YYYY-MM-DD, had failed.", a lot it was prepared from not released or past its own last day of use) and "Lot Y it was prepared from was rejected."; "The stock of this lot is not counted yet: record a stock count to start counting it."; "Lot X is counted in mL: give the quantity in µL, mL or L." (a unit of another kind; no density is assumed); "Lot X is counted in mL: N unit is too small a quantity to count in it." (the converted quantity would need more than 9 decimals); "Only 12.5 mL of lot X is left in stock. Record a stock count first if more is there."
- **Units**: only units of the same kind convert, exactly, by a power of ten. A lot counted in units (containers or items) goes down only by uses and counts given in units, never by an amount in g or mL.
- **Effect**: in one transaction a stock entry of kind "Used" is added (negative change, the balance after it, the quantity as given and its unit) and the audit event `reagent.stock_used` is written with the entry and your reason. The lot's revision does not change.
- **Emptied lot**: when the balance reaches zero on a released lot, it is recorded used up in the same transaction, in your name, with the audit event `reagent.used_up` (reason "Nothing is left in stock."), and a requalification awaiting approval is withdrawn.
- **Counts as a use**: a recorded quantity used counts as the lot's first use. The lot is then rejected only by quality with a signature, and an opening cannot be dated after it.
- The stock entries are append-only; the database refuses any change or deletion and refuses entries on a rejected or used-up lot.
- Not enforced by this page: that the lot's use in a test is also recorded; the test's own checks apply there.

## Related pages

- Reagent lot record (Cancel and success return here; its **Stock** section lists the entries)
- Record stock count
- [Reagents and standards](/laboratory/reagents/)
