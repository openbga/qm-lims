---
title: Record opening of a reagent lot
urls: laboratory:reagent_open
views: laboratory.views.reagent_open
templates: ops/form.html
models: laboratory.ReagentLot, core.AuditEvent
reviewed: 2026-12-14
summary: Record the day a purchased reagent or reference standard lot was first opened, once. A lot with an in-use period is not used until this is recorded, and its last day of use follows from it.
---

## Common tasks
### Record the opening
1. Check [[Opened on]]. It starts as today's date; change it to the day the container was first opened.
2. Add a [[Note]] if useful, then select [[Record opening]]. The lot record opens with the last day of use.
### Leave without recording
1. Select [[Cancel]] to return to the lot record. Nothing changes.
## Good to know
- The opening is recorded once and cannot be changed.
- With an in-use period, the opening day counts as the first day. The last day of use becomes the earlier of the expiry date (or requalified day) and the period's last day.
- The opening cannot be dated in the future, before the lot was received, or after the lot was first used, a quantity of it recorded as used or a solution prepared from it.
- A lot with an in-use period cannot be used until its opening is recorded. A lot without one keeps its expiry date or requalified day.

## Purpose

Record when a purchased lot was opened, so its in-use period and last day of use can be applied.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority.
- The page opens in the shared form dialog over the lot record; the page itself is the fallback without JavaScript.

## Layout

- Breadcrumbs (Reagents and standards, the lot, Record opening), title "Record opening of LOT", an introduction naming the lot, its name and lot number and explaining the effect on the last day of use ("It has an in-use period of N days: its last day of use becomes the earlier of its expiry date (YYYY-MM-DD) and the period's last day, the opening day counting as the first." or "It has no in-use period: its last day of use stays its expiry date (YYYY-MM-DD)."; for a lot already requalified, "its requalified last day of use (YYYY-MM-DD)" takes the place of "its expiry date (YYYY-MM-DD)"), then "The opening is recorded once and cannot be changed.", the form in one panel, and a **Cancel** / **Record opening** row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record opening** | Always | Analyst, Quality; others receive 403 | Saves the opening and returns to the lot. The confirmation gives its last day of use in the laboratory’s date format. A refusal shows an error summary and keeps your entries (status 422). |
| **Cancel** | Always | Any | Returns to the lot record without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Opened on | `ReagentLot.opened_on` | Date, starts as today | Yes | "The day the container was first opened. It counts as the first day of the in-use period." |
| Note | `AuditEvent.reason` | Text, max 2000 | No | "Optional, for example which container of the lot." Kept with the audit event |
| Expected revision (hidden) | `ReagentLot.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Refusals**: "This lot changed since you opened it. Review it and try again."; "A prepared solution is not opened: its preparation and expiry dates are its dates."; "A rejected lot is not opened."; "A used-up lot is not opened."; "The opening was already recorded: YYYY-MM-DD."; "The opening cannot be dated in the future."; "The lot was received on YYYY-MM-DD: it was not opened before."; "The lot was first used on YYYY-MM-DD: it was opened that day or before." (the first use is the earliest recorded use, the earliest quantity recorded as used from its stock or the earliest solution prepared from the lot).
- A lot requalified before it was opened ends its in-use period first when that comes before the requalified day.
- **Effect**: in one transaction the opening day, the person and the time are stored, the revision rises by 1, the last day of use is recomputed and the audit event `reagent.opened` is written with the lot before and after.
- A lot awaiting release can be opened; the record button is offered on any purchased lot that is not rejected, not used up and not yet opened.
- Not enforced by this page: whether the in-use period is right for the reagent; that is set when the lot is recorded.

## Related pages

- Reagent lot record (Cancel and success return here)
- [Reagents and standards](/laboratory/reagents/)
