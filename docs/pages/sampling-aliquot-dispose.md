---
title: Dispose of aliquot
urls: sampling:aliquot_dispose
views: sampling.aliquot_views.aliquot_dispose
templates: catalog/form.html
models: sampling.AliquotCustody, sampling.SampleAliquot, core.AuditEvent
reviewed: 2026-12-08
summary: Record the disposal of an aliquot once it has gone. Refused while the lot is in quarantine, an investigation is open or a hold is active. The record and custody stay.
---

## Common tasks
### Record a disposal
1. Enter [[How it was disposed of]] and the [[Reason]].
2. Select [[Record disposal]]. The aliquot record opens with the disposal in its custody.
### Back out
1. Select [[Cancel]]. Nothing is recorded.

## Good to know
- Record the disposal after the aliquot has gone. The page does not dispose of anything.
- While the lot is in Quarantine, an investigation is open on it or a hold is active on it, the page returns you to the aliquot with the reasons.
- It ends the aliquot: nothing more is recorded on it, and its record and custody stay.
- If the aliquot was consumed or sent to be tested, use Record used up instead.

## Purpose

Close the custody of an aliquot that was discarded, once nothing may need it.

## Who can use it

- Sign-in required. Analyst or Quality roles; others receive 403. An unknown aliquot returns 404.
- An account holding only the Admin role is refused (403).
- An aliquot that already ended, or one that is blocked, returns you to its record with the reasons.

## Layout

- Breadcrumbs (Samples, the sample, the aliquots it descends from if any, the aliquot, Dispose of), title "Dispose of", the introduction ("Record the disposal once the aliquot has gone. Nothing more is recorded on it afterwards; its record and custody stay."), the form and **Cancel** / **Record disposal** (danger style). With JavaScript the form opens in the shared form dialog (small).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record disposal** | Always | Analyst, Quality | Saves, shows "Disposal of <identifier> recorded." and returns to the aliquot record; refusals appear as an error summary (status 422) |
| **Cancel** | Always | Analyst, Quality | Returns to the aliquot record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| How it was disposed of | `AliquotCustody.method` | Text, max 200 | Yes | For example: discarded as chemical waste, or autoclaved and discarded |
| Reason | `AliquotCustody.reason`, `AuditEvent.reason` | Text, max 2000 | Yes | Why it was disposed of |

## Rules and hidden logic

- **Blockers**, checked when the page opens and again on saving under a lock on the lot: the lot is in Quarantine; an investigation of the lot is open (its tests may be repeated on the same material); a hold is active on the lot. Saving shows "Aliquot <id> cannot be disposed of yet: ..." with them.
- **Effect**: one custody record (kind Disposed of, with the method) and event `aliquot.disposed` are written together. Not a signature: no PIN is asked.
- The aliquot no longer counts as held at its place.

## Related pages

- Aliquot record (opened from here and returned to)
