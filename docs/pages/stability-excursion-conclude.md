---
title: Conclude storage excursion
urls: stability:excursion_conclude
views: stability.excursion_views.excursion_conclude
templates: ops/sign.html
models: stability.StorageExcursion, impact.Assessment, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-07
summary: Sign the review of a storage excursion: no effect on what was stored, or the effect assessed in a concluded impact assessment. Quality only, never the person who recorded the excursion or its end.
---

## Common tasks

### Conclude with no effect

1. Check the facts, including [[Records held]], against the monitoring evidence.
2. Choose No effect on what was stored in [[Conclusion]] and enter the [[Reason for the conclusion]].
3. Enter your [[Signing username]] and [[Signature PIN]], then select [[Sign conclusion]].

### Conclude as assessed

1. Conclude an impact assessment of the excursion first, from [[Assess impact]] on its record.
2. Choose Effect assessed in an impact assessment in [[Conclusion]] and enter the [[Reason for the conclusion]].
3. Enter your [[Signing username]] and [[Signature PIN]], then select [[Sign conclusion]].

### Set up your signature PIN

1. Select [[Enroll or change your signature PIN]] if you have no PIN yet.

### Leave without signing

1. Select [[Cancel]]. Nothing is signed.

## Good to know

- The records found at the location are frozen with your signature. The page refuses it if they changed since you opened it: reload and review them.
- You cannot sign if you recorded the excursion or its end. The page says so before asking for a PIN.
- The page shows the reason and no PIN field when the end is not recorded or an impact assessment of it is open.
- Concluding lifts the hold the excursion put on QC disposition and pull acceptance. It does not change any lot, sample or pull.

## Purpose

Quality's signed review of a storage excursion, with meaning **excursion_reviewed**: the evidence of the monitoring system and the records held at the location during it were reviewed, with the conclusion chosen.

## Who can use it

- Sign-in required. Role: Quality; others, and an account holding only Admin, receive 403. An unknown excursion returns 404.
- A user who may not sign sees a red "Not permitted" notice with the reason and **Back to record**, with no PIN field (403): "This excursion is no longer awaiting review.", "You recorded this excursion or its end. Another quality person reviews it." or the blocking reasons ("Record when the excursion ended first." or "IA-n of this excursion is still open: conclude or withdraw it.").

## Layout

- Title "Conclude". A signing dialog (a plain card without JavaScript, medium): the identifier and revision, the meaning, the facts, the signer, the link **Enroll or change your signature PIN**, the form, **Cancel** and the sign button. Opening the page never signs.
- Meaning text: "You sign that you reviewed the excursion, the evidence of the monitoring system and the records held at the location during it, with the conclusion chosen. The records are frozen with your signature."
- Facts: Location (code, name and storage condition), Began, Ended, What went outside, Monitoring evidence (system and reference), Records held ("<n> lot sample(s), <n> aliquot(s), <n> reserve sample(s), <n> stability study(ies) with <n> pull(s)").

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign conclusion** | Not denied | Quality | Signs with meaning **excursion_reviewed**; returns to the record with "EXC-n concluded." |
| **Cancel** / Escape | Always | Any | Returns to the record; nothing is signed |
| **Back to record** | Denied | Any | Returns to the record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Conclusion | `StorageExcursion.outcome` | No effect on what was stored, or Effect assessed in an impact assessment | Yes | What the review found |
| Reason for the conclusion | `StorageExcursion.decision_reason` | Text, max 4000 | Yes | What the monitoring evidence shows and why it has no effect on what was stored, or the impact assessment that assessed it |
| Signing username | — | Text | Yes | Must equal your own username |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature |
| Expected revision (hidden) | `StorageExcursion.revision` | Integer | Yes | The revision shown when the page opened |
| Records found (hidden) | — | Token | Yes | A fingerprint of the records the page showed |

## Rules and hidden logic

- **Preconditions**, checked again under lock: the excursion is awaiting review; you recorded neither it nor its end; its end is recorded; no impact assessment of it is open; a conclusion is chosen ("Choose the conclusion."); for Effect assessed, a concluded impact assessment of it exists ("Conclude an impact assessment of this excursion first."); for No effect, none was concluded ("IA-n assessed the effect of this excursion: conclude it as assessed.").
- **Stale page**: "The excursion changed since you opened it. Reload and review it." when its revision moved, and "The records held at the location during the excursion changed since you opened the page. Reload and review them before signing." when the records found are not the ones shown.
- **Identity, session and PIN**: type your own username and re-enter your PIN for every signature; a wrong username, wrong PIN, expired session or locked PIN is refused inline and nothing changes. Failed PIN attempts are counted and audited though the action is rejected.
- **Effect**: state becomes Concluded, the outcome, reason and time are set, and the excursion with the records it found (and the concluded assessment, for Effect assessed) is frozen in its evidence. The revision rises by 1; the audit event `signed.excursion_reviewed` and an immutable signature are written together.
- **Independence**: whoever recorded the excursion or its end cannot sign, whatever roles they hold.

## Related pages

- Storage excursion record (opened from here and returned to)
- [Storage excursions](/stability/excursions/)
- Impact assessment record (the assessment an assessed conclusion rests on)
