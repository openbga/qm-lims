---
title: Escalate investigation
urls: analytical:escalate
views: analytical.views.escalate
templates: analytical/form.html, analytical/_summary.html
models: analytical.Investigation, analytical.InvestigationEntry
reviewed: 2026-12-14
summary: Move a Phase I laboratory investigation to a Phase II full investigation. Reviewers and quality can escalate; no signature is needed.
---

## Common tasks
### Escalate the investigation
1. Explain why in [[Reason]]. It is kept as an escalation entry.
2. Select [[Escalate investigation]].
### Record the nonconformance with it
1. While none is recorded, enter the [[Quality system]] and [[Nonconformance number]], and the [[Link]] if it has one.
2. Select [[Escalate investigation]]. Leave the number and the link empty to record nothing.
### Keep the investigation in Phase I
1. Select [[Cancel]] to return to the investigation without escalating.
### Request a nonconformance in Lab Ops

1. Choose a [[Proposed severity for Lab Ops]] and leave the manual number and link empty.
2. Select [[Escalate investigation]]. The record shows the request as waiting.

## Good to know
- The lot, or the stability pull, stays held in both phases.
- Escalating does not need a laboratory assessment first.
- The proposed severity appears when Lab Ops is configured and its nonconformance module is available. You can also enter a manual reference.
- Only a Phase I investigation can be escalated.
- An escalation entry is not counted as investigative work, so it does not stop you from concluding later.

## Purpose

Move a Phase I laboratory investigation to a Phase II full investigation.

## Who can use it

- Sign-in required. **Reviewers** or **quality**; others receive 403.
- No signature and no independence check.
- **Admin** alone, or a superuser without a lab role, receives 403 when opening the page or posting it; admin is not a scientific role. Admin together with the required role may act, subject to the same independence rules.

## Layout

- Heading "Escalate INV-n". Summary: Investigation, Lot, Trigger, Nonconformance (when one is recorded), Record revision.
- Form: **Reason**, then **Quality system**, **Nonconformance number** and **Link** while no nonconformance is recorded, hidden revision, **Cancel**, **Escalate investigation**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Escalate investigation** | Always | Reviewer, quality | "INV-n escalated to a full investigation."; returns to the investigation |
| **Cancel** | Always | Same | Returns to the investigation |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | `InvestigationEntry.text`, `AuditEvent.reason` | Text, max 2000 | Yes | Stored as an Escalation entry |
| Quality system | `Nonconformance.system` | Text, max 80 | When a number or a link is given | Shown while none is recorded; starts with the system of the latest reference recorded |
| Nonconformance number | `Nonconformance.number` | Text, max 60 | Same | Its number in that system |
| Link | `Nonconformance.link` | https:// or http:// address, max 500 | No | Its address in that system |
| Expected revision (hidden) | `Investigation.revision` | Integer | Yes | Revision when the page opened |
| Proposed severity for Lab Ops | Saved request | Minor, Major or Critical | When requesting Lab Ops | Creates an unsigned request. Lab Ops staff review the proposal |

## Rules and hidden logic

- **Wrong state**: opening or submitting this page when the record is not in the right state redirects to the investigation with the warning "Only a Phase I investigation can be escalated.".
- **Preconditions**: Phase I only; stale page "Record changed. Reload and review before continuing."
- **Effect**: phase becomes Phase II full investigation, an Escalation entry is added, the revision rises by 1, `investigation.escalated` is audited with the phases before and after.
- The lot stays held in both phases. The **Escalate investigation** link is shown only in Phase I.
- **Nonconformance**: with no number and no link nothing is recorded, even though the system is filled in with the one last used. A number needs its system, a link needs a number, and the link must start with https:// or http:// (messages as on Record or correct the nonconformance of an investigation). It is stored with the escalation, in the same transaction, with the audit event `nonconformance.recorded` (reason "Nonconformance recorded at the escalation."). A recorded reference or an active request takes the place of the manual fields.
- Not enforced by this page: a laboratory assessment is not required before escalating.
- **Lab Ops request**: choose a proposed severity or enter a manual reference. Saving creates the request and the attributed audit event `nonconformance.lab_ops_requested` in the same transaction as this step. Delivery runs later. The request is offered once per record. The field is offered on Lab Ops's answer of the last minute; saving asks Lab Ops again and is refused when it cannot open nonconformances.

## Related pages

- Investigation record (return target).
