---
title: Record requalification of a reagent lot
urls: laboratory:reagent_requalify
views: laboratory.requalification_views.reagent_requalify
templates: ops/form.html
models: laboratory.ReagentLot, laboratory.Requalification, core.AuditEvent
reviewed: 2026-12-14
summary: Record the evidence that a released reagent or reference standard is still fit for use and the later last day of use it supports. Nothing changes until a quality person who did not record it approves it.
---

## Common tasks
### Record a requalification
1. Check [[Tested on]]. It starts as today; change it to the day the lot was tested or examined.
2. Name the laboratory's procedure and its version in [[Procedure]], and state what was tested and the results in [[Evidence]].
3. Enter the [[New last day of use]], then select [[Record requalification]]. A quality person who did not record it then approves it.
### Leave without recording
1. Select [[Cancel]] to return to the lot record. Nothing changes.
## Good to know
- Recording changes nothing. The lot's last day of use stays as it is until a quality person other than you signs the approval.
- Only a released reagent or reference standard that is not used up is requalified. A prepared solution is prepared again instead.
- The new last day of use is later than the lot's current one, not before today and at most ten years ahead.
- Only one requalification of a lot awaits approval at a time. Withdraw the one waiting before recording another.
- If the lot changed since you opened the page, the save is refused: review the record and try again.

## Purpose

Record the evidence for a requalification of a purchased lot, and the later last day of use it supports, for a quality person to approve.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority.
- The page opens in the shared form dialog over the lot record; the page itself is the fallback without JavaScript.

## Layout

- Breadcrumbs (Reagents and standards, the lot, Record requalification), title "Record requalification of LOT", an introduction naming the lot, its name and lot number, its last day of use now and its expiry date, saying nothing changes until a quality person who did not record the requalification approves it with a signature, and that only a released reagent or reference standard that is not used up is requalified where the laboratory's procedure allows it; then the form in one panel and a **Cancel** / **Record requalification** row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record requalification** | Always | Analyst or Quality; others receive 403 | Returns to the lot with the proposed last day of use in the laboratory’s date format. The current date stays in force until another person in Quality approves the change. A refusal shows an error summary and keeps your entries (status 422). |
| **Cancel** | Always | Any | Returns to the lot record without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Tested on | `Requalification.tested_on` | Date, starts as today | Yes | "The day the lot was tested or examined for its requalification." |
| Procedure | `Requalification.procedure` | Text, max 200 | Yes | "The laboratory's procedure that allows the lot to be requalified, with its version." |
| Evidence | `Requalification.evidence` | Text, max 4000 | Yes | "What was tested or examined and the results against the procedure's acceptance criteria, or the record that holds them." Also the reason of the audit event |
| New last day of use | `Requalification.new_last_use_on` | Date | Yes | "Later than the lot's last day of use now, and not before today." |
| Expected revision (hidden) | `ReagentLot.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Refusals**: "Name the procedure that allows the lot to be requalified."; "State what was tested or examined and the results." (blank or only spaces); "The testing cannot be dated in the future."; "This lot changed since you opened it. Review it and try again."; "A prepared solution is not requalified: prepare it again from lots fit for use."; "A rejected lot is not requalified."; "Only a released lot is requalified: this one awaits release."; "A used-up lot is not requalified."; "The lot's last day of use is YYYY-MM-DD: a requalification sets a later day. To stop using the lot earlier, record it used up or reject it."; "The new last day of use cannot be before today."; "The new last day of use is at most ten years from today."; "The lot was received on YYYY-MM-DD: it was not tested before."; "A requalification of this lot already awaits approval."
- **Effect of recording**: in one transaction the requalification is stored as **Awaiting approval** (what it records cannot be edited), and the audit event `reagent.requalification_recorded` is written with the record and the lot's last day of use then. The lot, its revision and its dates do not change. No signature.
- **What changes at approval** (see Approve requalification): from the signing moment the lot's last day of use is the new day. It replaces the expiry date. A lot opened after that moment still ends its in-use period first when that comes before the new day; a lot opened before it takes the new day. Checks made for a moment before the approval keep the earlier dates, so what was refused stays refused. Solutions already prepared from the lot keep their own last day, and a solution prepared later uses the lot's last day in force at its preparation. A prepared solution is never requalified.
- The record button is offered on a released, purchased, not used-up lot with no requalification awaiting approval. It is the main action when the lot is Expired; otherwise it is under **More**.
- Not enforced by this page: whether the laboratory's procedure allows the lot to be requalified, or that the evidence meets its criteria. The approver judges that.

## Related pages

- Reagent lot record (Cancel returns here; **Requalifications** lists them)
- Approve requalification and Withdraw requalification
- [Reagents and standards](/laboratory/reagents/)
