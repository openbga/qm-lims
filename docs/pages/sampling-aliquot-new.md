---
title: Take aliquot
urls: sampling:aliquot_new
views: sampling.aliquot_views.aliquot_new
templates: catalog/form.html
models: sampling.SampleAliquot, sampling.SampleReceipt, quality.Sample, stability.StorageLocation, core.AuditEvent
reviewed: 2026-12-14
summary: Record a portion taken from a received lot sample, put in a container of its own and stored in a place in use. The aliquot gets an identifier from the sample's reference.
---

## Common tasks
### Record an aliquot
1. Read [[Left after aliquots and tests]] above the form, then enter [[Quantity taken]], [[Unit]] and [[Taken at]].
2. Say what it is for in [[What it is for]], optionally name the [[Container]], and choose [[Stored in]].
3. Select [[Record aliquot]]. The aliquot record opens with its identifier.
### Back out
1. Select [[Cancel]]. Nothing is recorded.

## Good to know
- An aliquot taken from one of its aliquots is recorded from that aliquot's record, with [[Take aliquot]], and comes out of that aliquot, not out of this sample.
- Label the container with the identifier shown on the aliquot record. [[Print label]] on that record prints it with a QR code.
- You cannot take more than is left after the aliquots and what tests used from the sample itself. A withdrawn aliquot or a withdrawn use counts as left.
- Give the quantity in a unit of the same kind as the sample was received in; the page converts it exactly.
- The time cannot be before the sample arrived or in the future. An aliquot recorded by mistake is withdrawn, not edited.

## Purpose

Record each portion taken from a lot sample so that what is left of the sample, where each portion is and what became of it stay traceable.

## Who can use it

- Sign-in required. Analyst or Quality roles; others receive 403. An unknown sample returns 404.
- An account holding only the Admin role is refused (403).
- A sample that cannot give an aliquot returns you to the sample record with an error (see Rules).

## Layout

- Breadcrumbs (Samples, the sample, Take aliquot), title "Take aliquot", the introduction ("Record a portion of the sample put in a container of its own. It is identified by the sample's reference and its number; label its container with that identifier."), the facts Sample, Lot, Quantity received and Left after aliquots and tests, then the form in groups Aliquot, Use and Storage, with **Cancel** and **Record aliquot**. With JavaScript the form opens in the shared form dialog (large).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record aliquot** | Always | Analyst, Quality | Saves, shows "Aliquot <identifier> recorded." and opens the aliquot record; refusals appear as an error summary (status 422) with your entries kept |
| **Cancel** | Always | Analyst, Quality | Returns to the sample record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Quantity taken | `SampleAliquot.quantity` | Decimal, up to 4 decimals, more than 0 | Yes | How much was taken |
| Unit | `SampleAliquot.quantity_unit` | Choice: units of the same kind as the quantity received; starts as the unit received | Yes | Mass, volume or items follow the sample |
| Taken at | `SampleAliquot.taken_at` | Date and time, laboratory time zone; starts now | Yes | When it was taken |
| What it is for | `SampleAliquot.purpose`, `AuditEvent.reason` | Text, max 2000 | Yes | For example the tests, or a laboratory it is sent to |
| Container | `SampleAliquot.container` | Text, max 200 | No | The container it was put in |
| Stored in | `SampleAliquot.location` | Choice of storage locations in use | Yes | Where the aliquot is put |
| Sample, Lot, Quantity received, Left after aliquots and tests | — | Display | — | Quantity received less the aliquots taken from the sample itself and what tests used from it directly; withdrawn aliquots and uses left out |

## Rules and hidden logic

- For an individual container, use the sample’s own label and quantity. Receipt, storage and aliquots apply to this sample. Rejection of an individual blocks QC even when enough other containers have been sampled.
- **Refused before the form** (back to the sample record with an error): "Sample <ref> was disposed of."; "Sample <ref> was not received; record its receipt first."; "The receipt of sample <ref> awaits quality assessment; aliquots are taken once it is accepted."; "Sample <ref> was rejected on receipt; no aliquot is taken from it."; "Nothing is left of sample <ref> to take an aliquot from."
- **Checked again on saving, under a lock** on the lot and sample: the quantity is more than zero, in a unit of the kind received ("Sample <ref> was received in <unit>: give the quantity in ..."), at most 4 decimals, and not more than is left ("Only <quantity> is left of sample <ref>."). "An aliquot is not taken before the sample arrived." and "The time taken cannot be in the future." The place must still be in use. A purpose is required ("Say what the aliquot is for.").
- **Identifier**: "<sample reference>-A<n>". Numbers count up from 1 among the aliquots taken from the sample itself and are never reused, even after a withdrawal. Aliquots taken from its aliquots are numbered under those aliquots. A number whose identifier an aliquot of another sample already has (sample references are typed) is passed over.
- **Effect**: the aliquot and the event `aliquot.taken` (with the quantity left) are written together. Not a signature: no PIN is asked. The sample, its receipt and the lot do not change.

## Related pages

- Sample record (opened from here and returned to)
- Aliquot record (opened after saving)
- [Storage locations](/stability/locations/)
