---
title: Withdraw requalification of a reagent lot
urls: laboratory:requalification_withdraw
views: laboratory.requalification_views.requalification_withdraw
templates: ops/form.html
models: laboratory.Requalification, core.AuditEvent
reviewed: 2026-12-02
summary: Withdraw a requalification that still awaits approval, with a reason. The lot's dates do not change and the withdrawn record stays. Whoever recorded it, or a quality person, withdraws it.
---

## Common tasks
### Withdraw a requalification
1. Explain in [[Reason]] why it is withdrawn, for example that it was recorded in error.
2. Select [[Withdraw requalification]]. The lot record opens and the requalification shows as Withdrawn.
### Leave without withdrawing
1. Select [[Cancel]] to return to the lot record. Nothing changes.
## Good to know
- Only a requalification that still awaits approval is withdrawn. An approved one cannot be withdrawn.
- Withdrawing does not change the lot's last day of use. The withdrawn record stays under Requalifications with its reason.
- Only the person who recorded it or a quality person withdraws it. Another analyst is refused.
- After a withdrawal a new requalification can be recorded.

## Purpose

Take back a requalification recorded in error or no longer wanted before it is approved, keeping it in the lot's record.

## Who can use it

- Sign-in required. Roles: Analyst or Quality to open the page; others receive 403.
- On save, only the person who recorded the requalification or a quality person is accepted: "Only the person who recorded a requalification or a quality person withdraws it."
- An account holding only the Admin role is refused (403). Admin plus a role listed here has exactly that role's authority.
- The record's **Withdraw requalification** button is under **More**, shown to the recorder and to Quality while one awaits approval.

## Layout

- Breadcrumbs (Reagents and standards, the lot, Withdraw requalification), title "Withdraw requalification of LOT", an introduction naming the new day, the time and the person who recorded it and saying the lot's last day of use does not change and the withdrawn requalification stays in its record; the form in one panel and a **Cancel** / **Withdraw requalification** row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Withdraw requalification** | Always | The analyst or quality person who recorded it, or any Quality user; anyone else receives 403 when the page opens | Marks it Withdrawn and opens the lot record with "Requalification withdrawn; the lot's dates are unchanged."; refusals appear as an error summary and your entry is kept (status 422) |
| **Cancel** | Always | Any | Returns to the lot record without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | `Requalification.withdrawal_reason` | Text, max 2000 | Yes | Why it is withdrawn; also the reason of the audit event |
| Expected revision (hidden) | `Requalification.revision` | Integer | Yes | Revision of the requalification shown when the page opened |

## Rules and hidden logic

- **Refusals**: "State why the requalification is withdrawn." (blank or only spaces); "Only the person who recorded a requalification or a quality person withdraws it."; "This requalification changed since you opened it. Review it."; "This requalification no longer awaits approval."
- **Effect**: in one transaction the requalification becomes **Withdrawn** with the person, time and reason, its revision rises by 1 and the audit event `reagent.requalification_withdrawn` is written with the record before and after. The lot and its revision do not change. No signature.
- Withdrawing and approving at the same moment are serialized: the one that comes second is refused, usually because the requalification changed since its page was opened ("This requalification changed since you opened it. Review it." or "Record changed. Reload and review before signing."), otherwise because it no longer awaits approval.
- Rejecting the lot or recording it used up withdraws a requalification awaiting approval automatically, in the name of the person who did it, with the reason "The lot was rejected." or "The lot was recorded as used up."

## Related pages

- Reagent lot record (Cancel returns here)
- Record requalification and Approve requalification
