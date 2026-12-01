---
title: Review monitoring sample
urls: monitoring:sample_review
views: monitoring.views.sample_review
templates: ops/sign.html
models: monitoring.Sample, monitoring.Reading, core.ElectronicSignature, core.AuditEvent, core.PINCredential
reviewed: 2026-12-01
summary: Sign the review of a monitoring sample and its readings. Reviewer only, and never someone who took, logged, recorded or corrected any of it. The signature freezes the readings and their excursions.
---

## Common tasks

### Review the sample

1. Check how the sample was taken and each reading with its judgement.
2. Enter your [[Signing username]], a [[Reason for signing]] and your [[Signature PIN]].
3. Select [[Sign and review]]. You return to the sample.

### Find out why you cannot review

1. If [[Not permitted]] shows, read the reason and select [[Back to record]].

## Good to know

- After you sign, no reading is added or corrected. A parameter still unread stays unread; the page lists it under Not read.
- Excursions among the readings stay open for quality to investigate. Reviewing does not close them.
- You cannot review a sample you took, logged, recorded readings of or corrected, even with the reviewer role.
- Five wrong PINs in a row lock your PIN for 15 minutes. Failed attempts are recorded.

## Purpose

Signs the review of a sample awaiting review, with meaning **reviewed**.

## Who can use it

- Sign-in required. **reviewer** role only; others, including admin alone, receive 403.
- Refused with a reason, no PIN control and status 403: "MS-n is already reviewed.", "MS-n has no readings yet." or "You took, logged or recorded readings of this sample; another reviewer reviews it."

## Layout

- Title "Review sample · MS-n". Breadcrumbs (Monitoring, Samples, MS-n, Review sample), then a signing dialog (a plain card without JavaScript): the sample and revision, what the signature means, the facts, the signer, the link "Enroll or change your signature PIN", the form, **Cancel** and **Sign and review**. Opening the page never signs.
- **Facts**: Point, Taken, Taken by, Occupancy, Limits, Why there is no reading (when so), one line for each current reading (the parameter, then the reading and its judgement) and Not read (parameters without a reading).
- **Denied**: a red "Not permitted" notice with the reason and **Back to record**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and review** | Not denied | Reviewer, independent | Signs; message "MS-n reviewed."; returns to the sample |
| **Cancel** | Not denied | Reviewer | Returns; nothing is signed |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Signing username | — | Text | Yes | Must equal your own username |
| Reason for signing | audit reason | Text, max 2000 | Yes | Recorded with the signature |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature |
| Expected revision (hidden) | `Sample.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- Meaning text: "You have checked how this sample was taken and its readings against the records. Your signature freezes its readings and the excursions they are; no reading is added or corrected afterwards."
- **Checks at signing** (under the sample's lock): the sample awaits review; you are not among those who took or logged it, recorded its readings or corrected one (403 with the independence reason). A stale record is refused with "Record changed. Reload and review before signing."
- **Effect**: one transaction stores the frozen content (schema `oq.monitoring-sample/1`: the point, the limits version and its hash, the sample details, the parameters that apply but were not read, and every reading, current or corrected) and its hash, sets the state to Reviewed with the signing time, raises the revision, and writes audit event `signed.reviewed` and an immutable signature bound to the new revision.
- **PIN and session**: the usual refusals (no PIN, wrong PIN, lock, different username, expired session); failed attempts are audited though the review is refused.
- **Database guards**: a reviewed sample and its readings can no longer be changed.

## Related pages

- Monitoring sample record
- [Signature PIN](/signature-pin/)
