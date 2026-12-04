---
title: Move reserve sample
urls: stability:reserve_move
views: stability.storage_views.reserve_move
templates: ops/form.html
models: stability.ReserveSample, stability.ReserveCustody, stability.StorageLocation, core.AuditEvent
reviewed: 2026-12-04
summary: Record that a reserve sample was moved to another storage location in use. The move is kept in its custody; earlier places stay on record.
---

## Common tasks
### Record a move
1. Read where the reserve is now in the introduction ("Now in ...").
2. Choose the new place in [[Move to]] and enter the [[Reason for the move]].
3. Select [[Record move]]. The reserve record opens with the move in its custody.
### Back out
1. Select [[Cancel]]. Nothing is recorded.
## Good to know
- Record the move once the reserve sample is physically in its new place. The page does not move anything.
- Only storage locations in use are offered, and not the place the reserve is in now.
- A move cannot be edited or removed. A wrong move is corrected by recording another move.
- A disposal page opened before the move goes stale, so quality must reload it before signing.

## Purpose

Keep the custody of a reserve sample complete: each move records where it was, where it went, who recorded it and why.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403. An unknown reserve returns 404.
- An account holding only the Admin role is refused (403). Admin plus a role listed here has exactly that role's authority.

## Layout

- Breadcrumbs (Reserve samples, the reserve, Move), title "Move", the introduction ("Now in <place>. Record the move once the reserve sample is in its new location; it is kept in its custody."), the form and a **Cancel** / submit row. With JavaScript the form opens in the shared form dialog (small).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record move** | Always | Analyst, Quality | Saves, shows "Moved to <code>." and returns to the reserve record; refusals appear as an error summary (status 422) with your entries kept |
| **Cancel** | Always | Any | Returns to the reserve record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Move to | `ReserveCustody.to_location` | Choice: locations in use, shown as "code · name (condition)", except the current one | Yes | The new place |
| Reason for the move | `ReserveCustody.reason`, `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the custody record and the event |

## Rules and hidden logic

- **Where it is now**: the destination of the latest move, else the place it was recorded in; a reserve recorded with its place as text only has no location until its first move, and the custody row then shows "as recorded" under From.
- **Checks under locks**: the destination must still be in use ("Storage location <code> is retired."); the reserve must be retained ("Reserve sample <id> was disposed of; nothing more is recorded on it."); the destination must differ from the current place ("Reserve sample <id> is already in <code>.").
- **Effect**: one custody record (kind Moved, from and to), the reserve's revision rises by 1, and event `reserve.moved` is written, together.
- Not a signature: no PIN is asked.

## Related pages

- Reserve sample record (opened from here and returned to)
- [Storage locations](/stability/locations/)
