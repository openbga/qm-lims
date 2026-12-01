---
title: Approve monitoring limits
urls: monitoring:limits_approve
views: monitoring.views.limits_approve
templates: ops/sign.html
models: monitoring.Limits, monitoring.LimitLine, monitoring.Point, core.ElectronicSignature, core.AuditEvent, core.PINCredential
reviewed: 2026-12-01
summary: Sign the approval of a draft limits version of a monitoring point, trend rules included. Quality only, never the person who drafted or changed it. Samples taken from then on are judged by it.
---

## Common tasks

### Approve the limits

1. Check the point, classification, basis, each parameter's limits and the trend rules shown.
2. Enter your [[Signing username]], a [[Reason for signing]] and your [[Signature PIN]].
3. Select [[Sign and approve]]. You return to the limits record.

### Find out why you cannot approve

1. If [[Not permitted]] shows, read the reason and select [[Back to record]].

## Good to know

- Approval takes effect when you sign: samples taken from then on are judged by this version. A sample taken earlier keeps the version in force when it was taken.
- The version in force until now is marked Superseded and stays in the record.
- You cannot approve a draft you drafted or changed, or one where you added or removed a parameter or set the trend rules. Another quality person does.
- Five wrong PINs in a row lock your PIN for 15 minutes. Failed attempts are recorded.

## Purpose

Signs the approval of a draft limits version, with meaning **approved**.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- Refused with a reason, no PIN control and status 403: "CODE vN is already approved.", "CODE is retired: its draft is not approved.", "You drafted or changed this version; another quality person approves it." or "Not ready to approve." followed by what is missing (for example "Add at least one parameter.").

## Layout

- Title "Approve limits · CODE vN". Breadcrumbs (Monitoring, the point, Limits vN, Approve limits), then a signing dialog (a plain card without JavaScript): the version and revision, what the signature means, the facts, the signer, the link "Enroll or change your signature PIN", the form, **Cancel** and **Sign and approve**. Opening the page never signs.
- **Facts**: Point, Classification, Basis of the limits, one line per parameter (its name, unit and occupancy) with its alert level and action limit in words, and Trend rules (each rule in words, or "None").
- **Denied**: a red "Not permitted" notice with the reason and **Back to record**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and approve** | Not denied | Quality, independent | Signs; message "CODE vN approved."; returns to the limits record |
| **Cancel** | Not denied | Quality | Returns; nothing is signed |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Signing username | — | Text | Yes | Must equal your own username |
| Reason for signing | audit reason | Text, max 2000 | Yes | Recorded with the signature |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature |
| Expected revision (hidden) | `Limits.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- Meaning text: "You approve these alert levels, action limits and trend rules for this point. From the moment you sign, every sample taken there is judged by them, and the version in force before stops applying."
- **Checks at signing** (again under the point's lock): the version is a draft; the point is not retired; you did not draft or change it, set its trend rules, nor add or remove a parameter (403 with the independence reason); the version has at least one parameter and every parameter passes its checks; no sample of the point logged as taken after the signing moment (up to five minutes ahead of the clock) is judged by the version in force, or the approval is refused: "MS-n is logged as taken at …, after now: approve these limits after that time." A stale record is refused with "Record changed. Reload and review before signing."
- **Effect**: one transaction ends the version in force (superseded time set, audit event `monitoring_limits.superseded` with "Superseded by version N: <reason>"), stores the frozen content (schema `oq.monitoring-limits/2`: the point, classification, basis, parameters and a "trend" block with the rules and their numbers) and its hash, sets the state to Approved with the signing time, raises the revision, and writes audit event `signed.approved` and an immutable signature bound to the new revision.
- **Which version judges a sample**: the one approved at or before the moment the sample was taken and not superseded by then. Logging a sample and approving limits both hold the point, so the two cannot interleave.
- **PIN and session**: the usual refusals (no PIN, wrong PIN, lock, different username, expired session); failed attempts are audited though the approval is refused.
- **Database guards**: an approved version cannot be changed except for its superseded time.

## Related pages

- Limits record
- Monitoring point record
- [Signature PIN](/signature-pin/)
