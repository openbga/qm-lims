---
title: Record or correct the nonconformance of an impact assessment
urls: impact:nonconformance
views: impact.views.assessment_nonconformance
templates: catalog/form.html
models: nonconformances.Nonconformance, nonconformances.LabOpsRequest, impact.Assessment, core.AuditEvent
reviewed: 2026-12-14
summary: Record which nonconformance an open impact assessment raised (quality system, number, optional link), or correct the one recorded with a reason. Quality only; no signature.
---

## Common tasks

### Record the nonconformance

1. On the assessment, select [[Record nonconformance]].
2. Enter the [[Quality system]] and the [[Nonconformance number]]. Add the [[Link]] if the system has one.
3. Select [[Record nonconformance]]. You return to the record.

### Correct the nonconformance

1. On the assessment, select [[More]] then [[Correct nonconformance]].
2. Change the system, number or link and explain the change in [[Reason for the correction]].
3. Select [[Correct nonconformance]].

### Cancel a waiting Lab Ops request

1. As quality, select [[Cancel Lab Ops request]] on the open record.
2. Give a [[Reason for cancellation]] and select [[Cancel Lab Ops request]].
3. Use [[Record nonconformance]] to enter a reference by hand if needed.

## Good to know

- Manual entry records the number and optional link you type. A connected deployment can also open a Lab Ops nonconformance through a saved request.
- You can change it only while the assessment is open. The conclusion keeps a copy, and after that it cannot be changed.
- Every change moves the assessment to a new revision, so a page opened earlier is refused as out of date. Reload it.
- A correction needs a reason and a different value. The earlier value stays in the audit trail.

## Purpose

Say which nonconformance in the quality system follows from the assessment. An assessment carries at most one. It sits beside the "Quality-system reference", which is unchanged.

## Who can use it

- Sign-in required. **Quality** only; others, and an account holding only Admin, receive 403.
- No signature and no PIN. Having taken part in the assessment does not bar you from recording it.
- A concluded or withdrawn assessment redirects to the record with the warning "This impact assessment is no longer open.".

## Layout

When a Lab Ops request is active, quality sees the cancellation form instead of manual entry.
It shows the current request status, the cancellation reason and the hidden record revision.
If no reference or request exists, a connected deployment offers **Request Lab Ops nonconformance**
beside the number field. It opens the request form: **Proposed severity for Lab Ops**, the hidden
record revision and where the form was opened from.

- Breadcrumbs (Impact assessments, IA-n, Record nonconformance or Correct nonconformance), title "Record nonconformance · IA-n" or "Correct nonconformance · IA-n", and the introduction "The nonconformance is the record in the quality system where the corrective action is followed. The assessment's conclusion keeps it with its signature."
- Facts: Assessment, Cause, Period of concern, Nonconformance (once recorded) and Records ("N affected · N not affected"), then one line for each affected record.
- Form: **Quality system**, **Nonconformance number**, **Link**, with **Reason for the correction** when correcting, a hidden revision, **Cancel** and the submit button. With JavaScript it opens in the shared form dialog (medium).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record nonconformance** | None recorded yet | Quality | Stores it; message "Nonconformance of IA-n recorded."; returns to the record |
| **Correct nonconformance** | One is recorded | Quality | Changes it; message "Nonconformance of IA-n corrected."; returns to the record |
| **Request Lab Ops nonconformance** | No reference and no request, Lab Ops connected | Quality | Saves an unsigned request with the proposed severity; message "Nonconformance request saved. Waiting for Lab Ops."; returns to the record |
| **Cancel Lab Ops request** | Open with an undelivered request | Quality | Stops delivery, saves the reason and returns to the record |
| **Cancel** | Always | Quality | Returns to the record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Quality system | `Nonconformance.system` | Text, max 80, one line | Yes | The system that holds the nonconformance. Starts with the system of the latest reference recorded anywhere, or the recorded one when correcting |
| Nonconformance number | `Nonconformance.number` | Text, max 60, one line | Yes | Its number in that system, for example NC-000123 |
| Link | `Nonconformance.link` | Address starting https:// or http://, max 500 | No | Its address in that system |
| Reason for the correction | `AuditEvent.reason` | Text, max 2000 | When correcting | Why the reference changes |
| Expected revision (hidden) | `Assessment.revision` | Integer | Yes | Revision when the page opened |
| Reason for cancellation | `LabOpsRequest.cancellation_reason`, `AuditEvent.reason` | Text, max 2000 | When cancelling | Why delivery should stop. Shown on the record until a reference is entered by hand |
| Proposed severity for Lab Ops | Saved request | Minor, Major or Critical | When requesting Lab Ops | Lab Ops staff review the proposal |
| Step (hidden) | `LabOpsRequest.step` | "record" or "conclusion" | When requesting Lab Ops | Where the request form was opened from: this page, or the conclusion page's link |

## Rules and hidden logic

- **Validation messages**: "Name the system that holds the nonconformance."; "Give the system's name on one line, in at most 80 characters."; "Give the nonconformance number." (a link without a number); "Give the number on one line, in at most 60 characters."; "Give an address that starts with https:// or http://."; "Give an address of at most 500 characters."; "Say why the reference is corrected."; "The reference entered is the one recorded; nothing changed.".
- **Preconditions**: assessment open ("This impact assessment is no longer open."); revision as shown ("The assessment changed since you opened it. Reload and review."). Checked again under the lock when submitting.
- **Effect**: one transaction records or corrects the reference, raises the assessment revision by 1 and writes the audit event `nonconformance.recorded` or `nonconformance.corrected` (with the value before and after and your reason). The recording step is kept as "At the start", "From the record" or "At the conclusion".
- **Frozen at the conclusion**: the signed conclusion keeps the reference in the assessment's evidence, or the reason none is needed. The reference cannot change once the assessment is concluded or withdrawn; the service and the database both refuse it, and a reference is never deleted.
- Manual entry trusts the system, number and link you give. The Lab Ops link runs a separate request form.
- **Lab Ops request**: the request keeps where it was made, and tells Lab Ops: "From the record" from this page, "At the conclusion" from the conclusion page's link. Another step is refused. The link is offered on Lab Ops's answer of the last minute; saving asks Lab Ops again and is refused with "Lab Ops is unavailable for new requests. Enter a reference by hand when available." when it cannot open nonconformances. One request is kept per assessment.
- **Lab Ops cancellation**: quality can cancel an undelivered request on an open record. A delivered request is refused. Cancellation advances the source revision and writes `nonconformance.lab_ops_cancelled` with your reason. The request keeps who cancelled it, when and why, and the record shows them until a reference is entered by hand. The cancelled request no longer counts at conclusion, and this record can now take a manual reference. A request whose delivery stopped does not count either: cancel it here, then enter the reference.

## Related pages

- Impact assessment record (return target)
- New impact assessment and Conclude impact assessment (both can record it too)
