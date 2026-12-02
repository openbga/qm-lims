---
title: Record or correct the nonconformance of an investigation
urls: analytical:investigation_nonconformance
views: analytical.views.investigation_nonconformance
templates: analytical/form.html, analytical/_summary.html
models: nonconformances.Nonconformance, analytical.Investigation, core.AuditEvent
reviewed: 2026-12-01
summary: Record which nonconformance an open investigation raised (quality system, number, optional link), or correct the one recorded with a reason. Reviewers and quality; no signature.
---

## Common tasks

### Record the nonconformance

1. On the investigation, select [[Record nonconformance]].
2. Enter the [[Quality system]] and the [[Nonconformance number]]. Add the [[Link]] if the system has one.
3. Select [[Record nonconformance]]. You return to the investigation.

### Correct the nonconformance

1. On the investigation, select [[Correct nonconformance]].
2. Change the system, number or link and explain the change in [[Reason for the correction]].
3. Select [[Correct nonconformance]].

## Good to know

- This is a reference you type. Nothing is sent to or read from any other system, and the link is not followed.
- You can change it only while the investigation is open. The conclusion keeps a copy, and after that it cannot be changed.
- Every change moves the investigation to a new revision. A conclusion page opened earlier is refused as out of date: reload it.
- A correction needs a reason and a different value. The earlier value stays in the audit trail.

## Purpose

Say which nonconformance in the quality system follows from the investigation. An investigation carries at most one. It sits beside the entries' "Controlled reference", which is unchanged.

## Who can use it

- Sign-in required. **Reviewer** or **quality**; others, including analysts, auditors and an account holding only Admin, receive 403.
- No signature, no PIN and no independence check: a person who wrote entries or generated data for the investigation can still record it.
- A closed investigation redirects to the record with the warning "This investigation is closed.".

## Layout

- Heading "Record nonconformance · INV-n", or "Correct nonconformance · INV-n" once one is recorded. Summary: Investigation, Lot (or the stability or reassessment subject), Trigger, Nonconformance (once recorded), Record revision.
- Form: **Quality system**, **Nonconformance number**, **Link**, with **Reason for the correction** when correcting, a hidden revision, **Cancel** and the submit button. With JavaScript it opens in the shared form dialog (medium).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record nonconformance** | None recorded yet | Reviewer, quality | Stores it; message "Nonconformance of INV-n recorded."; returns to the investigation |
| **Correct nonconformance** | One is recorded | Reviewer, quality | Changes it; message "Nonconformance of INV-n corrected."; returns to the investigation |
| **Cancel** | Always | Same | Returns to the investigation |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Quality system | `Nonconformance.system` | Text, max 80, one line | Yes | The system that holds the nonconformance. Starts with the system of the latest reference recorded anywhere, or the recorded one when correcting |
| Nonconformance number | `Nonconformance.number` | Text, max 60, one line | Yes | Its number in that system, for example NC-000123 |
| Link | `Nonconformance.link` | Address starting https:// or http://, max 500 | No | Its address in that system |
| Reason for the correction | `AuditEvent.reason` | Text, max 2000 | When correcting | Why the reference changes |
| Expected revision (hidden) | `Investigation.revision` | Integer | Yes | Revision when the page opened |

## Rules and hidden logic

- **Validation messages**: "Name the system that holds the nonconformance."; "Give the system's name on one line, in at most 80 characters."; "Give the nonconformance number." (a link without a number); "Give the number on one line, in at most 60 characters."; "Give an address that starts with https:// or http://."; "Give an address of at most 500 characters."; "Say why the reference is corrected."; "The reference entered is the one recorded; nothing changed.".
- **Preconditions**: investigation open; revision as shown ("Record changed. Reload and review before continuing."). Checked again on submitting.
- **Effect**: one transaction records or corrects the reference, raises the investigation revision by 1 and writes the audit event `nonconformance.recorded` (reason "Nonconformance recorded from the record." unless one is given) or `nonconformance.corrected` (with the value before and after and your reason). The recording step is kept as "From the record", "At the escalation" or "At the conclusion".
- **Frozen at the conclusion**: the signed conclusion keeps a copy of the reference, or the reason none is needed. The reference cannot change once the investigation is closed; the service and the database both refuse it, and a reference is never deleted.
- The reference does not replace the "Controlled reference" of an entry or any hand-typed text elsewhere.
- Not enforced by this page: that the system, number or link exist. Nothing is checked in or sent to another system; opening it in OpenBGA Lab Ops is later work.

## Related pages

- Investigation record (return target; shows the Nonconformance panel and history)
- Escalate investigation and Conclude investigation (both can record it too)
