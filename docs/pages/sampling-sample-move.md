---
title: Move sample
urls: sampling:sample_move
views: sampling.sample_views.sample_move
templates: catalog/form.html
models: sampling.SampleCustody, sampling.SampleReceipt, stability.StorageLocation, core.AuditEvent
reviewed: 2026-12-07
summary: Record that a received lot sample was moved to another storage location in use. The move is kept in its custody; earlier places stay on record.
---

## Common tasks
### Record a move
1. Read where the sample is now in the introduction ("Now in ...").
2. Choose the new place in [[Move to]] and enter the [[Reason for the move]].
3. Select [[Record move]]. The sample record opens with the move in its custody.
### Back out
1. Select [[Cancel]]. Nothing is recorded.
## Good to know
- Record the move once the sample is physically in its new place. The page does not move anything.
- Only storage locations in use are offered, and not the place the sample is in now.
- A move cannot be edited or removed. A wrong move is corrected by recording another move.
- A sample that was not received cannot be moved: record its receipt first.

## Purpose

Keep the custody of a lot sample complete: each move records where it was, where it went, who recorded it and why.

## Who can use it

- Sign-in required. Analyst or Quality roles; others receive 403. An unknown sample returns 404.
- An account holding only the Admin role is refused (403). Admin plus a role listed here has exactly that role's authority.
- A sample that was disposed of, or never received, returns you to the sample with an error.

## Layout

- Breadcrumbs (Samples, the sample, Move), title "Move", the introduction ("Now in <place>. Record the move once the sample is in its new location; it is kept in its custody."; "no registered location" when it has none), the form and **Cancel** / **Record move**. With JavaScript the form opens in the shared form dialog (small).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record move** | Always | Analyst, Quality | Saves, shows "<ref> moved to <code>." and returns to the sample record; refusals appear as an error summary (status 422) with your entries kept |
| **Cancel** | Always | Analyst, Quality | Returns to the sample record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Move to | `SampleCustody.to_location` | Choice: locations in use, except the current one | Yes | The new place |
| Reason for the move | `SampleCustody.reason`, `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the custody record and the event |

## Rules and hidden logic

- **Where it is now**: the destination of the latest move, else the place of the receipt.
- **Refusals**: "Sample <ref> was disposed of." and "Sample <ref> was not received; record its receipt first." (returned to the sample); under lock, "Storage location <code> is retired." and "Sample <ref> is already in <code>."
- **Effect**: one custody record (kind Moved, from and to) and event `sample.moved` are written together. Not a signature: no PIN is asked. The lot's revision does not change.
- **Storage locations**: a location that holds a lot sample not disposed of, or an aliquot not ended, cannot be retired.

## Related pages

- Sample record (opened from here and returned to)
- [Storage locations](/stability/locations/)
