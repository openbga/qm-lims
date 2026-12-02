---
title: New reagent lot
urls: laboratory:reagent_new
views: laboratory.views.reagent_new
templates: ops/form.html
models: laboratory.ReagentLot, suppliers.Supplier, core.AuditEvent
reviewed: 2026-12-01
summary: Record a received reagent or reference standard lot, with its supplier from the register, or a solution prepared from a released lot. No lot can be used until a different reviewer releases it.
---

## Common tasks
### Record a received reagent or standard
1. Enter [[Identifier]], choose [[Kind]], and enter [[Name]] and [[Lot number]]. Choose [[Supplier]] from the register.
2. Enter [[Received or prepared on]], [[Expiry date]] and [[Storage condition]]. Add [[In-use period after opening]] if your procedure sets one, and [[Assigned purity]] with [[Purity unit]] if certified.
3. Add [[Certificate ref]] or [[Certificate url]], give a [[Reason]] and select [[Record lot]].
### Record a prepared solution
1. Choose [[Prepared solution]] in [[Kind]] and its source lot in [[Parent]]. Leave [[Supplier]] empty.
2. Describe the diluent, amounts and calculation in [[Preparation note]], and state the [[Storage condition]].
3. Set an [[Expiry date]] no later than the source lot's last day of use, give a [[Reason]] and select [[Record lot]].
### Leave without recording
1. Select [[Cancel]] to return to the list. Nothing is saved.
## Good to know
- Only released lots that are not used up are offered in Parent, and the source and its own sources must still be eligible for use.
- A prepared solution is not dated before its source lot was received or opened, cannot outlive its last day of use, and has no supplier and no in-use period.
- A reagent or reference standard with an in-use period is not used until someone records its opening. Its last day of use is then the earlier of the expiry date and the period's end.
- Give the purity and its unit together, or neither. The received or prepared date cannot be in the future.
- Provenance cannot be edited after recording. Only release, opening, certificate files, used up or rejection change the lot.

## Purpose

Record a received reagent or standard lot, or a prepared solution, with its provenance.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority, and independence rules (no self-review) still apply.

## Layout

- Breadcrumbs (Laboratory, Reagents and standards, New reagent lot), title, the introduction "A lot cannot be used until a different reviewer signs its release. A reagent or reference standard names its supplier from the register; with an in-use period it is used only once its opening is recorded. A prepared solution needs a released source lot and cannot outlive it.", the form in one panel, and a **Cancel** / submit row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record lot** | Always | Analyst or Quality; others receive 403 | Saves and opens the new lot with "Lot recorded; independent release needed before use."; domain refusals appear as an error summary and your entries are kept (status 422) |
| **Cancel** | Always | Any | Returns without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Identifier | `ReagentLot.identifier` | Text, max 60, unique | Yes | Your internal ID |
| Kind | `ReagentLot.kind` | Reagent / Reference standard / Prepared solution | Yes | Prepared solutions need a source lot |
| Name, Lot number | `ReagentLot.name`, `.lot_number` | Text, max 160 / 80 | Yes | Identity and supplier lot |
| Supplier | `ReagentLot.registered_supplier`, `.supplier` | Choice from the supplier register (search) | Reagent and reference standard; empty for a prepared solution | The register's name is kept with the lot. "From the supplier register; required for a reagent or reference standard, left empty for a prepared solution. A quality user adds suppliers to the register." |
| Received or prepared on | `ReagentLot.received_on` | Date | Yes | Receipt or preparation date |
| Expiry date | `ReagentLot.expiry_date` | Date | Yes | "From the label, or set at preparation. The last day of use is this day, or the in-use period's last day when that comes first." Not before the received date (database check); for a prepared solution not after the source's last day of use |
| Storage condition | `ReagentLot.storage_condition` | Text, max 200 | Yes | For example 2–8 °C, protected from light |
| In-use period after opening | `ReagentLot.in_use_days` | Whole days, 1 to 3650 | No | Reagent or reference standard only. The lot is then used only once its opening is recorded, for this many days counting the opening day |
| Assigned purity / Purity unit | `ReagentLot.assigned_purity`, `.purity_unit` | Decimal, 0 or more, up to 12 digits with 6 decimals; unit text, max 20 (for example % w/w) | Together or neither | "Give the purity and its unit together." |
| Parent | `ReagentLot.parent` | Choice of released lots not used up, by identifier | Prepared solutions only | Source lot; refused for other kinds |
| Preparation note | `ReagentLot.preparation_note` | Text | No | Diluent, amounts, calculation |
| Certificate ref / url | `ReagentLot.certificate_ref`, `.certificate_url` | Text, max 200; http(s) link, max 500 | No | Controlled external evidence |
| Reason | `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the event |

## Rules and hidden logic

- Messages: "A prepared solution needs its source lot."; "The source lot must be released for use and still eligible: …" followed by the reasons; "A solution is not prepared before its source lot was received on YYYY-MM-DD."; "A solution is not prepared before its source lot was opened on YYYY-MM-DD."; "A prepared solution cannot outlive its source lot: its last day of use is YYYY-MM-DD."; "Only a prepared solution has a source lot."; "Receipt or preparation cannot be dated in the future."; "State the lot's storage condition."; "Choose the lot's supplier from the supplier register."; "A prepared solution has no supplier and no in-use period: its expiry date is its last day of use."; on the fields "Choose the supplier from the register.", "A prepared solution has no supplier." and "A prepared solution has no in-use period: its expiry date is its last day.".
- The source lot and every lot it was prepared from must be released and eligible (not rejected, not past its last day of use).
- The page opens in the shared form dialog over the list; the page itself is the fallback without JavaScript.
- The lot starts Awaiting release and cannot be used until a different reviewer signs its release. Provenance fields cannot be edited. Event `reagent.received`.

## Related pages

- [Reagents and standards](/laboratory/reagents/)
