---
title: New reagent lot
urls: laboratory:reagent_new
views: laboratory.views.reagent_new
templates: ops/form.html
models: laboratory.ReagentLot, suppliers.Supplier, core.AuditEvent
reviewed: 2026-12-06
summary: Record a received reagent or reference standard lot, with its supplier from the register. No lot can be used until a different reviewer releases it.
---

## Common tasks
### Record a received reagent or standard
1. Enter [[Identifier]], choose [[Kind]], and enter [[Name]] and [[Lot number]]. Choose [[Supplier]] from the register. Tick [[Culture medium]] for a microbiological medium bought ready to use.
2. Enter [[Received on]], [[Expiry date]] and [[Storage condition]]. Add [[In-use period after opening]] if your procedure sets one, and [[Assigned purity]] with [[Purity unit]] if certified.
3. Add [[Certificate ref]] or [[Certificate url]], give a [[Reason]] and select [[Record lot]].
### Record a solution prepared in the laboratory
1. Leave this form and select [[New prepared solution]] on the reagent list. A solution is recorded with the lots it was prepared from.
### Leave without recording
1. Select [[Cancel]] to return to the list. Nothing is saved.
## Good to know
- The supplier must be chosen from the register. A quality user adds suppliers to the register.
- A lot with an in-use period is not used until someone records its opening. Its last day of use is then the earlier of the expiry date and the period's end.
- A culture medium bought ready to use is recorded here, not a reference standard. It is released only once a growth-promotion check of it passed. A prepared solution has its own form.
- Give the purity and its unit together, or neither. The received date cannot be in the future.
- Provenance cannot be edited after recording. Only release, opening, standardization, growth-promotion checks, requalification, certificate files, used up or rejection change the lot.

## Purpose

Record a received reagent or standard lot with its provenance. A prepared solution is recorded on its own page.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority, and independence rules (no self-review) still apply.

## Layout

- Breadcrumbs (Laboratory, Reagents and standards, New reagent lot), title, the introduction "A lot cannot be used until a different reviewer signs its release. A reagent or reference standard names its supplier from the register; with an in-use period it is used only once its opening is recorded. A culture medium is released only once a growth-promotion check of it passed. A solution prepared in the laboratory is recorded with New prepared solution.", the form in one panel, and a **Cancel** / submit row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record lot** | Always | Analyst or Quality; others receive 403 | Saves and opens the new lot with "Lot recorded; independent release needed before use."; domain refusals appear as an error summary and your entries are kept (status 422) |
| **Cancel** | Always | Any | Returns without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Identifier | `ReagentLot.identifier` | Text, max 60, unique | Yes | Your internal ID |
| Kind | `ReagentLot.kind` | Reagent / Reference standard | Yes | A prepared solution is not offered here |
| Culture medium | `ReagentLot.culture_medium` | Checkbox | No | "A microbiological medium bought ready to use: it is released only once a growth-promotion check of it passed. Not for a reference standard." Refused with a reference standard: "A reference standard is not a culture medium." (also by a database check) |
| Name, Lot number | `ReagentLot.name`, `.lot_number` | Text, max 160 / 80 | Yes | Identity and supplier lot |
| Supplier | `ReagentLot.registered_supplier`, `.supplier` | Choice from the supplier register (search) | Yes | The register's name is kept with the lot. "From the supplier register. A quality user adds suppliers to the register." |
| Received on | `ReagentLot.received_on` | Date | Yes | Receipt date |
| Expiry date | `ReagentLot.expiry_date` | Date | Yes | "From the label. The last day of use is this day, or the in-use period's last day when that comes first." Not before the received date (database check) |
| Storage condition | `ReagentLot.storage_condition` | Text, max 200 | Yes | For example 2–8 °C, protected from light |
| In-use period after opening | `ReagentLot.in_use_days` | Whole days, 1 to 3650 | No | The lot is then used only once its opening is recorded, for this many days counting the opening day |
| Assigned purity / Purity unit | `ReagentLot.assigned_purity`, `.purity_unit` | Decimal, 0 or more, up to 12 digits with 6 decimals; unit text, max 20 (for example % w/w) | Together or neither | "Give the purity and its unit together." |
| Certificate ref / url | `ReagentLot.certificate_ref`, `.certificate_url` | Text, max 200; http(s) link, max 500 | No | Controlled external evidence |
| Reason | `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the event |

## Rules and hidden logic

- Messages: "Record a prepared solution with the lots it was prepared from."; "Receipt or preparation cannot be dated in the future."; "State the lot's storage condition."; "A reference standard is not a culture medium."; "Choose the lot's supplier from the supplier register."; on the fields "Give the purity and its unit together.".
- The page opens in the shared form dialog over the list; the page itself is the fallback without JavaScript.
- A culture medium needs a passing growth-promotion check before a reviewer can release it (see Record growth-promotion check on the lot record).
- The lot starts Awaiting release and cannot be used until a different reviewer signs its release. Provenance fields cannot be edited. Event `reagent.received`.

## Related pages

- [Reagents and standards](/laboratory/reagents/)
