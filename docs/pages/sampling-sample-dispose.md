---
title: Dispose of sample
urls: sampling:sample_dispose
views: sampling.sample_views.sample_dispose
templates: catalog/form.html
models: sampling.SampleCustody, quality.Sample, stability.Hold, core.AuditEvent
reviewed: 2026-12-04
summary: Record that a lot sample was disposed of, once nothing may still need it. Nothing more is recorded on it afterwards; its receipt and custody stay.
---

## Common tasks
### Record the disposal
1. Say how it was done in [[How it was disposed of]] and why in [[Reason]].
2. Select [[Record disposal]]. The sample record shows it as Disposed of.
### Find out why disposal is refused
1. Read the error on the sample record. It names each reason: the lot in Quarantine, an open investigation, a stability pull not yet accepted, or an active hold.
### Back out
1. Select [[Cancel]]. Nothing is recorded.
## Good to know
- Record the disposal once the sample has gone. The page does not dispose of anything.
- A sample of a lot in Quarantine, or of a lot with an open investigation, may still be retested, so it cannot be disposed of.
- An active hold on the lot always blocks disposal. A sample rejected on receipt is held only by a hold.
- A disposal cannot be undone, and the sample's place is cleared.

## Purpose

Close the custody of a lot sample by recording how and why it was disposed of, when nothing may still need it.

## Who can use it

- Sign-in required. Analyst or Quality roles; others receive 403. An unknown sample returns 404.
- An account holding only the Admin role is refused (403). Admin plus a role listed here has exactly that role's authority.

## Layout

- Breadcrumbs (Samples, the sample, Dispose of), title "Dispose of", the introduction "Record the disposal once the sample has gone. Nothing more is recorded on it afterwards; its receipt and custody stay.", the form and **Cancel** / **Record disposal** (danger button). With JavaScript the form opens in the shared form dialog (small).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record disposal** | Nothing blocks disposal | Analyst, Quality | Saves, shows "Disposal of <ref> recorded." and returns to the sample record |
| **Cancel** | Always | Analyst, Quality | Returns to the sample record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| How it was disposed of | `SampleCustody.method` | Text, max 200 | Yes | Help: "For example: discarded as chemical waste, or used up in testing." |
| Reason | `SampleCustody.reason`, `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the custody record and the event |

## Rules and hidden logic

- **Blockers** (each is shown when you open the page, which then returns to the sample with an error): "Sample <ref> was disposed of."; "Lot <number> is in quarantine: its tests may still be repeated on this sample."; "<investigation> is open on lot <number>: its tests may be repeated on this sample."; "Stability pull <study · time point> takes its material from this sample and is not accepted yet." for a pulled, unaccepted pull of an active study whose evidence is this sample; "<hold> (<kind> hold) is active on lot <number>: <reason>". Holds on a reserve sample do not count. A sample rejected on receipt skips the quarantine and investigation reasons.
- **Rechecked on submit** under the lot lock: "Sample <ref> cannot be disposed of yet: " followed by the reasons. "Say how the sample was disposed of." when How is empty.
- **Effect**: one custody record (kind Disposed of, from the place it was in) and event `sample.disposed` are written together. A sample is disposed of once. Not a signature: no PIN is asked.
- **Afterwards**: the sample takes no move, and it no longer counts among the samples held in its location.

## Related pages

- Sample record (opened from here and returned to)
- Lot testing, Holds
