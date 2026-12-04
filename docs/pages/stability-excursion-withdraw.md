---
title: Withdraw storage excursion
urls: stability:excursion_withdraw
views: stability.excursion_views.excursion_withdraw
templates: ops/sign.html
models: stability.StorageExcursion, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-04
summary: Sign that a storage excursion was recorded in error. It stays on record and no longer holds anything back. Quality only, never the person who recorded the excursion or its end.
---

## Common tasks

### Withdraw the excursion

1. Check the facts, including [[Records held]].
2. Enter [[Why it was recorded in error]].
3. Enter your [[Signing username]] and [[Signature PIN]], then select [[Sign withdrawal]].

### Set up your signature PIN

1. Select [[Enroll or change your signature PIN]] if you have no PIN yet.

### Leave without signing

1. Select [[Cancel]]. Nothing is signed.

## Good to know

- Withdraw only an excursion recorded in error. One that happened is concluded, not withdrawn.
- A withdrawn excursion stays on record and in its location's list, but no longer holds back a QC disposition or a pull's acceptance.
- It cannot be withdrawn while an impact assessment of it that is not withdrawn exists. Withdraw that first, or conclude the excursion.
- You cannot sign if you recorded the excursion or its end, whatever roles you hold.

## Purpose

Quality's signed record that a storage excursion was recorded in error, with meaning **withdrawn**.

## Who can use it

- Sign-in required. Role: Quality; others, and an account holding only Admin, receive 403. An unknown excursion returns 404.
- A user who may not sign sees a red "Not permitted" notice with the reason and **Back to record**, with no PIN field (403): "This excursion is no longer awaiting review.", "You recorded this excursion or its end. Another quality person reviews it." or "IA-n assesses this excursion: withdraw it first, or conclude the excursion."

## Layout

- Title "Withdraw". A signing dialog (a plain card without JavaScript, medium): the identifier and revision, the meaning, the facts, the signer, the link **Enroll or change your signature PIN**, the form, **Cancel** and the sign button. Opening the page never signs.
- Meaning text: "You sign that this excursion was recorded in error. It stays on record and no longer holds back a QC disposition or a pull's acceptance."
- Facts: Location, Began, Ended, What went outside, Monitoring evidence, Records held (as on Conclude).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign withdrawal** | Not denied | Quality | Signs with meaning **withdrawn**; returns to the record with "EXC-n withdrawn." |
| **Cancel** / Escape | Always | Any | Returns to the record; nothing is signed |
| **Back to record** | Denied | Any | Returns to the record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Why it was recorded in error | `StorageExcursion.decision_reason` | Text, max 2000 | Yes | Recorded with the signature |
| Signing username | — | Text | Yes | Must equal your own username |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature |
| Expected revision (hidden) | `StorageExcursion.revision` | Integer | Yes | The revision shown when the page opened |

## Rules and hidden logic

- **Preconditions**, checked again under lock: the excursion is awaiting review; you recorded neither it nor its end; no impact assessment of it exists that was not withdrawn.
- **Stale page**: "The excursion changed since you opened it. Reload and review it."
- **Identity, session and PIN**: type your own username and re-enter your PIN for every signature; a wrong username, wrong PIN, expired session or locked PIN is refused inline and nothing changes. Failed PIN attempts are counted and audited though the action is rejected.
- **Effect**: state becomes Withdrawn with the time and reason set; the revision rises by 1; the audit event `signed.withdrawn` and an immutable signature are written together. The excursion no longer holds back QC disposition or pull acceptance, and impact assessments cannot be started for it.
- **Independence**: whoever recorded the excursion or its end cannot sign, whatever roles they hold.

## Related pages

- Storage excursion record (opened from here and returned to)
- [Storage excursions](/stability/excursions/)
