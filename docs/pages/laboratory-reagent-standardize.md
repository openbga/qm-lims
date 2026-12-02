---
title: Record standardization of a reagent lot
urls: laboratory:reagent_standardize
views: laboratory.views.reagent_standardize
templates: ops/form.html
models: laboratory.ReagentLot, laboratory.Standardization, core.AuditEvent
reviewed: 2026-12-02
summary: Record the factor found when a volumetric prepared solution was standardized. The solution is not used until one is recorded; each use keeps the factor that holds when it is used.
---

## Common tasks
### Record a standardization
1. Check [[Standardized on]]. It starts as today; change it to the day of the standardization.
2. Enter the [[Factor]] (actual concentration divided by the nominal one, for example 1.0023).
3. Say how in [[How it was standardized]] (primary standard and its lot, amounts, titrant volumes, calculation or worksheet), then select [[Record standardization]].
### Leave without recording
1. Select [[Cancel]] to return to the lot record. Nothing changes.
## Good to know
- Only a volumetric solution is standardized. Until one is recorded the solution is refused at use and entry, and the record shows "Not standardized".
- A standardization cannot be changed. Record a new one to replace it; each use keeps the factor that held when it was used.
- The date is not in the future, not before the preparation day, not after the last day of use and not before the latest one recorded.
- A rejected or used-up solution is not standardized.
- If the lot changed since you opened the page, the save is refused: review the record and try again.

## Purpose

Record the standardization of a volumetric solution with its factor, so the solution can be used and the factor is kept with each use.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority.
- The page opens in the shared form dialog over the lot record; the page itself is the fallback without JavaScript.

## Layout

- Breadcrumbs (Reagents and standards, the lot, Record standardization), title "Record standardization of LOT", an introduction naming the lot and its name, the latest standardization ("The latest standardization, on YYYY-MM-DD, gave the factor F." or "None is recorded yet: the solution is not used until one is."), "Each use of the solution keeps the factor that holds when it is used. A standardization cannot be changed once recorded.", the form in one panel, and a **Cancel** / **Record standardization** row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record standardization** | Always | Analyst or Quality; others receive 403 | Saves it and opens the lot record with "Standardization recorded; factor F."; refusals appear as an error summary and your entries are kept (status 422) |
| **Cancel** | Always | Any | Returns to the lot record without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Standardized on | `Standardization.standardized_on` | Date, starts as today | Yes | The day it was standardized |
| Factor | `Standardization.factor` | Decimal above zero, up to 12 digits with 6 decimals | Yes | "Actual concentration divided by the nominal one, for example 1.0023." |
| How it was standardized | `Standardization.note` | Text, max 4000 | Yes | Primary standard and its lot, amounts, titrant volumes and calculation, or the worksheet that holds them |
| Expected revision (hidden) | `ReagentLot.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Refusals**: "This lot changed since you opened it. Review it and try again."; "Only a volumetric solution is standardized."; "A rejected or used-up solution is not standardized."; "A standardization cannot be dated in the future."; "The solution was prepared on YYYY-MM-DD: it was not standardized before."; "The solution's last day of use is YYYY-MM-DD: it is not standardized after that day."; "The solution was last used on YYYY-MM-DD: a standardization is not dated before its last use." (a use, or a solution prepared from it); "Standardizations are recorded in order: the latest is dated YYYY-MM-DD."; "Say how the solution was standardized."; "The factor is above zero."
- **Which one holds**: at a given moment, the latest dated standardization recorded by then. The use evidence keeps that factor and its date. Review and approval refuse a result recorded with a volumetric solution that had no standardization by the moment of use ("It was a volumetric solution with no standardization recorded.").
- **Effect**: in one transaction the standardization is stored (it cannot be edited), the lot revision rises by 1 and the audit event `reagent.standardized` is written with the date, factor and note. No signature.
- Whoever records a standardization cannot release the solution afterwards, whatever roles they hold.
- A standardization counts from the moment it is recorded, as a release does: a use or a preparation dated earlier does not rely on it.
- The record button is offered on a volumetric solution that is not rejected or used up; it is the main action when the solution is released and not yet standardized.

## Related pages

- Reagent lot record (Cancel returns here; **Standardizations** lists them)
- [Reagents and standards](/laboratory/reagents/)
