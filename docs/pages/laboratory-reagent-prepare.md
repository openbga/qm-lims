---
title: New prepared solution
urls: laboratory:reagent_prepare
views: laboratory.views.reagent_prepare
templates: ops/preparation_form.html, ops/_component_row.html
models: laboratory.ReagentLot, laboratory.StockItem, laboratory.PreparationComponent, laboratory.StockEntry, core.AuditEvent
reviewed: 2026-12-14
summary: Record a solution prepared in the laboratory from one or more released lots, with the quantity taken of each. Its last day of use follows from the lots and its period. A different reviewer must release it.
---

## Common tasks
### Record a prepared solution
1. In [[Solution]] enter [[Identifier]], [[Name]], [[Batch number]] and [[Storage condition]]. Tick [[Volumetric solution]] for titration, or [[Culture medium]] for a medium, diluent or transport medium.
2. In each lot section choose the [[Lot used]], enter the [[Quantity taken]] and its [[Unit]]. Select [[Add a lot]] for another lot.
3. In [[Dates]] enter [[Prepared on]] and [[Period from preparation]]. Leave [[Earlier last day of use]] empty unless you need an earlier day.
4. In [[Stock]] optionally enter [[Quantity prepared]] and its unit. Add a [[Reason]] and select [[Record solution]].
### Set an earlier last day of use
1. Enter a day in [[Earlier last day of use]]. It cannot be later than the calculated day.
2. Leave it empty to take the calculated day, which the lot record then explains.
### Add the solution to a stock item
1. Choose the item in [[Stock item]], of the prepared solution kind. Or on its record select [[New prepared solution]], and the form opens with it named.
### Leave without recording
1. Select [[Cancel]] to return to the list. Nothing is saved.
## Good to know
- Every lot listed must be released and fit for use on the day of preparation. One refused lot refuses the whole solution, and the message names it.
- The last day of use is the earliest of the lots' last days of use and the end of the solution's own period. You can only shorten it. A requalified lot counts with its day then.
- A volumetric solution is not used until its standardization is recorded. A culture medium is released only once a growth-promotion check of this batch passed; it cannot also be volumetric.
- A counted lot loses the quantity taken; more than is left refuses the solution, a unit of another kind too. A lot emptied by it is recorded used up. The solution awaits a different reviewer's release.
- Each lot is listed once, at most 10 lots. A stock item is optional: a prepared solution item, with the stock unit of the item's kind (mass, volume or units).

## Purpose

Record a solution prepared in the laboratory from released lots (reagents, standards or other solutions), with the quantity taken of each, so its last day of use and its lineage are traceable.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority.
- The page opens in the shared form dialog (large) over the reagent list; the page itself is the fallback without JavaScript.

## Layout

- Breadcrumbs (Reagents and standards, New prepared solution), title, the introduction "List each lot used with the quantity taken. Every lot must be released and fit for use on the day of preparation. The solution's last day of use is the earliest of the lots' last days of use and the end of its own period; you can set an earlier day, never a later one. It cannot be used until a different reviewer signs its release; a culture medium, only once a growth-promotion check of this batch passed."
- **Solution** section: Identifier, Stock item, Name, Batch number, Storage condition, Volumetric solution, Culture medium.
- **Lots used**: one section per lot ("Lot used 1", "Lot used 2", ...) with Lot used, Quantity taken and Unit, followed by **Add a lot**. Two sections are there to fill in; without JavaScript only these are available.
- **Dates** section: Prepared on, Period from preparation, Earlier last day of use.
- **Stock** section: Quantity prepared, Unit the stock is counted in, Remind when this much is left.
- **Record** section: Preparation, Reason. Then **Cancel** and **Record solution**, and the note "The server records the time and your identity."

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record solution** | Always | Analyst or Quality; others receive 403 | Saves the solution and its lots and opens its record. The confirmation gives the last day of use in the laboratory’s date format and explains that the solution still needs independent release. A refusal shows an error summary and keeps your entries (status 422). |
| **Add a lot** | With JavaScript | Same | Adds another lot section (at most 10) |
| **Cancel** | Always | Any | Returns to the list without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Identifier | `ReagentLot.identifier` | Text, max 60, unique | Yes | "The laboratory's identifier, as on the solution's label." |
| Stock item | `ReagentLot.item` | Search of stock items (code, name, catalogue number) | No | "Optional: what is left of the lot is then added up with the item's other lots, against its reorder level. The item is of the lot's kind." Only a prepared solution item is accepted. Can also be set later from the lot |
| Name | `ReagentLot.name` | Text, max 160 | Yes | For example 0.1 M hydrochloric acid |
| Batch number | `ReagentLot.lot_number` | Text, max 80 | Yes | As on the solution's label |
| Storage condition | `ReagentLot.storage_condition` | Text, max 200 | Yes | For example 2–8 °C, protected from light |
| Volumetric solution | `ReagentLot.volumetric` | Checkbox | No | A solution of known concentration for titration: used only once its standardization, with its factor, is recorded |
| Culture medium | `ReagentLot.culture_medium` | Checkbox | No | "A microbiological medium, diluent or transport medium prepared in the laboratory: it is released only once a growth-promotion check of this batch passed." Not with Volumetric solution: "A volumetric solution is not a culture medium." |
| Lot used | `PreparationComponent.source` | Search of released lots not used up, leaving out a culture medium with a failed check of it in use in force | Yes, each row | A released lot, fit for use on the day of preparation. Each choice reads "IDENTIFIER · NAME", followed by " · 350 mL left" when its stock is counted |
| Quantity taken | `PreparationComponent.quantity` | Decimal above zero, up to 16 digits with 6 decimals | Yes, each row | Quantity of that lot taken |
| Unit | `PreparationComponent.unit` | Text, max 20 | Yes, each row | "For example g, mL or µL. For a lot whose stock is counted, a unit of the same kind, mass or volume: the quantity is taken from what is left." |
| Prepared on | `ReagentLot.received_on` | Date, starts as today | Yes | The preparation day, the first day of the period |
| Period from preparation | `ReagentLot.period_days` | Whole days, 1 to 3650 | Yes | How long your procedure lets the solution be used, counting the preparation day |
| Earlier last day of use | `ReagentLot.expiry_date` | Date | No | Empty takes the calculated day. Only an earlier day can be set |
| Quantity prepared | `StockEntry.change` (first entry) | Decimal above zero, up to 16 digits with 6 decimals | No | "Optional: what the lot holds in all, for example 2.5 L, or 4 units for four bottles." With it the solution's stock is counted |
| Unit the stock is counted in | `StockEntry.unit` | Choice: Not counted, mg, g, kg, µL, mL, L, units | With the quantity | The unit the solution's stock is counted in; a lot counted in units goes down only by uses and counts given in units |
| Remind when this much is left | `ReagentLot.stock_reminder` | Decimal above zero | No | Optional, in the same unit; planning lists the solution once this much or less is left |
| Preparation | `ReagentLot.preparation_note` | Text, max 4000 | No | Diluent, final volume and calculation |
| Reason | `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the event |

## Rules and hidden logic

- **Lots**: at least one, at most 10, each once; any filled section counts and blank ones are left out; each with a quantity above zero (at most 10 digits before the decimal point and 6 after it) and a unit. Messages: "List at least one lot used.", "A preparation lists at most 10 lots.", "List each lot once, with the whole quantity taken of it.", "The quantity taken is above zero.", "Give the unit of the quantity taken of each lot."
- **Fitness of each lot** is checked for the day of preparation (now, for today; the end of that day for an earlier date). A lot is refused when it is rejected ("Lot X was rejected."), used up ("Lot X is recorded as used up: no solution is prepared from it."), opened after the preparation day ("Lot X was opened on YYYY-MM-DD: a solution is not prepared from it before."), or was not fit that day ("Lot X was not fit for use on YYYY-MM-DD: …" with the reasons, such as not yet released, past its last day of use, a volumetric solution not yet standardized or a culture medium whose check in use had failed: "A check of it in use, read on YYYY-MM-DD, had failed."). A lot prepared from a rejected lot is refused too. Refusals of all lots are listed together.
- **Last day of use**: the earliest of each lot's last day of use in force at the moment of preparation (a requalification counts from its approval) and the last day of the solution's own period (the preparation day being the first). "A prepared solution cannot outlive the lots it was prepared from or its own period: its last day of use is at most YYYY-MM-DD, WHAT SETS IT. Leave the day empty or choose an earlier one." and "The last day of use cannot be before the preparation day." Each lot keeps its last day of use at preparation.
- **Stock item**: refused when it is of another kind: "Stock item X is a reagent: choose a stock item of the lot's own kind." (kind in lower case); and, when the solution's stock is counted, in a unit of another kind than the item's: "Stock item X is added up in mL: count the lot's stock in µL, mL or L." Checked again on the server with the item locked.
- **Started from a stock item** (`?item=` in the address, from New prepared solution on the item's record): the form starts with the item, its name and its unit as the stock unit, still editable. An unknown item, or one that is not a prepared solution, starts nothing.
- **Other refusals**: "A volumetric solution is not a culture medium.", "A preparation cannot be dated in the future.", "State the solution's storage condition.", and a supplier or in-use period is never accepted for a solution.
- **State**: the solution starts Awaiting release and cannot be used until a different reviewer signs its release. It cannot be opened (no in-use period). The record keeps the lots used, with quantities, as an unchangeable list.
- **Audit**: event `reagent.prepared` with the solution, each lot used (identifier, quantity, unit, last day of use and, for a volumetric lot, the factor and standardization day in force) and the calculated last day of use, with your reason. No signature. Each lot used keeps the same values on the record.
- **Stock of the solution**: the quantity and its unit come together; messages "The quantity is above zero.", "Give the quantity and the unit together.", "The reminder level is above zero.", "A reminder needs the quantity and its unit." With a quantity, the solution's first stock entry (kind Prepared) is added.
- **Stock taken from each lot** (only lots whose stock is counted; others are untouched; a lot whose stock was counted on a later day than the preparation date is not taken from, because that count already found what was left): the quantity is converted exactly to the lot's stock unit, only between units of the same kind, and an entry of kind "Taken for a preparation", linked to the solution, is added. A lot counted in units goes down only by a quantity given in units; an amount in g or mL leaves its count alone. Refusals, listed together with the others: "Lot X is counted in mL: give the quantity in µL, mL or L.", "Lot X is counted in mL: N unit is too small a quantity to count in it." and "Only 12.5 mL of lot X is left in stock. Record a stock count first if more is there." A source left with nothing is recorded used up in the same transaction (event `reagent.used_up`, reason "Nothing is left after the preparation of IDENTIFIER."). The audit event `reagent.prepared` gives the stock taken and left per lot and the solution's own entry.
- Lots are locked in a fixed order with the solution's whole lineage, so a rejection signed at the same moment is waited for and then applies.

## Related pages

- [Reagents and standards](/laboratory/reagents/)
- Reagent lot record (opens after recording; its **Lots used** section shows what was recorded)
- Record standardization (for a volumetric solution)
