---
title: Take aliquot
urls: sampling:aliquot_take
views: sampling.aliquot_views.aliquot_take
templates: catalog/form.html
models: sampling.SampleAliquot, quality.Sample, stability.StorageLocation, core.AuditEvent
reviewed: 2026-12-08
summary: Record a portion taken from a stored aliquot, put in a container of its own and stored in a place in use. The new aliquot is identified by the identifier of the aliquot it was taken from.
---

## Common tasks

### Record an aliquot taken from an aliquot

1. Read [[Left after aliquots and tests]] above the form, then enter [[Quantity taken]], [[Unit]] and [[Taken at]].
2. Say what it is for in [[What it is for]], optionally name the [[Container]], and choose [[Stored in]].
3. Select [[Record aliquot]]. The record of the new aliquot opens with its identifier.

### Back out

1. Select [[Cancel]]. Nothing is recorded.

## Good to know

- The new aliquot comes out of this aliquot, not out of the sample. For example SYN-S-1-A1 gives SYN-S-1-A1-A1, and its number counts the aliquots taken from SYN-S-1-A1.
- You cannot take more than is left of the aliquot after the aliquots taken from it and what tests used from it. Withdrawn aliquots and uses count as left.
- Give a unit of the kind the aliquot was taken in. The time cannot be before the aliquot was taken, to the minute, or in the future.
- Label the container with the new identifier. An aliquot recorded by mistake is withdrawn, not edited.

## Purpose

Record a portion taken from an aliquot of a lot sample, so that what is left of that aliquot, where the new portion is and what became of it stay traceable to the sample.

## Who can use it

- Sign-in required. Analyst or Quality roles; others receive 403. An unknown aliquot returns 404.
- An account holding only the Admin role is refused (403).
- An aliquot that ended, has nothing left or would get too long an identifier returns you to its record with an error (see Rules).

## Layout

- Breadcrumbs (Samples, the sample, the aliquots it descends from, the aliquot, Take aliquot), title "Take aliquot", the introduction ("Record a portion of this aliquot put in a container of its own. It is identified by this aliquot's identifier and its number; label its container with that identifier."), the facts Aliquot, Sample, Lot, Quantity taken and Left after aliquots and tests, then the form in groups Aliquot, Use and Storage, with **Cancel** and **Record aliquot**. With JavaScript the form opens in the shared form dialog (large).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record aliquot** | Always | Analyst, Quality | Saves, shows "Aliquot <identifier> recorded." and opens the record of the new aliquot; refusals appear as an error summary (status 422) with your entries kept |
| **Cancel** | Always | Analyst, Quality | Returns to the aliquot record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Quantity taken | `SampleAliquot.quantity` | Decimal, up to 4 decimals, more than 0 | Yes | How much was taken |
| Unit | `SampleAliquot.quantity_unit` | Choice: units of the same kind as the aliquot's unit; starts as that unit | Yes | Mass, volume or items follow the aliquot |
| Taken at | `SampleAliquot.taken_at` | Date and time, laboratory time zone; starts now | Yes | When it was taken |
| What it is for | `SampleAliquot.purpose`, `AuditEvent.reason` | Text, max 2000 | Yes | For example the tests, or a laboratory it is sent to |
| Container | `SampleAliquot.container` | Text, max 200 | No | The container it was put in |
| Stored in | `SampleAliquot.location` | Choice of storage locations in use | Yes | Where the new aliquot is put |
| Aliquot, Sample, Lot, Quantity taken, Left after aliquots and tests | — | Display | — | Left is the quantity taken less the aliquots taken from this aliquot and what tests used from it; withdrawn aliquots and uses left out |

## Rules and hidden logic

- **Refused before the form** (back to the aliquot record with an error): "Aliquot <id> was <used up, disposed of or withdrawn>."; "Nothing is left of aliquot <id> to take an aliquot from."; and an error when the identifier would pass 120 characters, naming the aliquot it was taken from, or the sample, as the place to take it from instead.
- **Checked again on saving**, under locks on the lot, the sample and the aliquot: the quantity is more than zero, in a unit of the kind the aliquot was taken in ("Aliquot <id> was taken in <unit>: give the quantity in ..."), at most 4 decimals, and not more than is left ("Only <quantity> is left of aliquot <id>."). A purpose is required ("Say what the aliquot is for.") and the place must still be in use.
- **Time**: "An aliquot is not taken before aliquot <id> was taken." (compared to the minute) and "The time taken cannot be in the future."
- **Identifier**: "<identifier of the aliquot>-A<n>". Numbers count up from 1 among the aliquots taken from this aliquot and are never reused, even after a withdrawal. A number whose identifier an aliquot of another sample already has (sample references are typed) is passed over. The new aliquot belongs to the same sample and lot.
- **Effect**: the aliquot and the event `aliquot.taken` (with `taken_from`, the aliquot it was taken from, and the quantity left of it) are written together. Not a signature: no PIN is asked. The sample, its receipt and the lot do not change, and the sample's own left quantity does not change.
- **Afterwards**: the aliquot it was taken from cannot be withdrawn while the new aliquot stands.

## Related pages

- Aliquot record (opened from here and returned to; shows the new aliquot under Aliquots)
- Take aliquot from a sample (the sample's own form)
- [Storage locations](/stability/locations/)
