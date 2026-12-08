---
title: Move aliquot
urls: sampling:aliquot_move
views: sampling.aliquot_views.aliquot_move
templates: catalog/form.html
models: sampling.AliquotCustody, sampling.SampleAliquot, stability.StorageLocation, core.AuditEvent
reviewed: 2026-12-08
summary: Record that an aliquot was moved to another storage location in use. The move is kept in its custody; earlier places stay on record.
---

## Common tasks
### Record a move
1. Read where the aliquot is now in the introduction ("Now in ...").
2. Choose the new place in [[Move to]] and enter the [[Reason for the move]].
3. Select [[Record move]]. The aliquot record opens with the move in its custody.
### Back out
1. Select [[Cancel]]. Nothing is recorded.

## Good to know
- Record the move once the aliquot is physically in its new place. The page does not move anything.
- Only storage locations in use are offered, and not the place the aliquot is in now.
- A move cannot be edited or removed. A wrong move is corrected by recording another move.
- Once an aliquot has been moved it can no longer be withdrawn; record it used up or dispose of it.

## Purpose

Keep the custody of an aliquot complete: each move records where it was, where it went, who recorded it and why.

## Who can use it

- Sign-in required. Analyst or Quality roles; others receive 403. An unknown aliquot returns 404.
- An account holding only the Admin role is refused (403).
- An aliquot that already ended returns you to its record with an error.

## Layout

- Breadcrumbs (Samples, the sample, the aliquots it descends from if any, the aliquot, Move), title "Move", the introduction ("Now in <place>. Record the move once the aliquot is in its new location; it is kept in its custody."), the form and **Cancel** / **Record move**. With JavaScript the form opens in the shared form dialog (small).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record move** | Always | Analyst, Quality | Saves, shows "<identifier> moved to <code>." and returns to the aliquot record; refusals appear as an error summary (status 422) with your entries kept |
| **Cancel** | Always | Analyst, Quality | Returns to the aliquot record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Move to | `AliquotCustody.to_location` | Choice: locations in use, except the current one | Yes | The new place |
| Reason for the move | `AliquotCustody.reason`, `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the custody record and the event |

## Rules and hidden logic

- **Where it is now**: the destination of the latest move, else where it was put when taken.
- **Refusals**: "Aliquot <id> was <used up, disposed of or withdrawn>." (returned to the record); under lock, "Storage location <code> is retired." and "Aliquot <id> is already in <code>."
- **Effect**: one custody record (kind Moved, from and to) and event `aliquot.moved` are written together. Not a signature: no PIN is asked.
- **Storage locations**: a location that holds an aliquot not ended cannot be retired.

## Related pages

- Aliquot record (opened from here and returned to)
- [Storage locations](/stability/locations/)
