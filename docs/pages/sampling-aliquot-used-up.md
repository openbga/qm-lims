---
title: Record aliquot used up
urls: sampling:aliquot_used_up
views: sampling.aliquot_views.aliquot_used_up
templates: catalog/form.html
models: sampling.AliquotCustody, sampling.SampleAliquot, core.AuditEvent
reviewed: 2026-12-08
summary: Record that nothing is left of an aliquot: it was used in tests or sent to be tested elsewhere. The aliquot ends and takes nothing more.
---

## Common tasks
### Record an aliquot used up
1. Write in [[Reason]] whether it was used in tests or sent elsewhere, and which.
2. Select [[Record used up]]. The aliquot record opens with the step in its custody.
### Back out
1. Select [[Cancel]]. Nothing is recorded.

## Good to know
- The reason is the only record of where the aliquot went, so name the tests or the laboratory.
- It ends the aliquot: no move, disposal or withdrawal can be recorded afterwards.
- It does not add the quantity back to the sample.
- Unlike disposal, it is not held back by quarantine, an open investigation or a hold.

## Purpose

Close the custody of an aliquot that was consumed or sent on, with the reason.

## Who can use it

- Sign-in required. Analyst or Quality roles; others receive 403. An unknown aliquot returns 404.
- An account holding only the Admin role is refused (403).
- An aliquot that already ended returns you to its record with an error.

## Layout

- Breadcrumbs (Samples, the sample, the aliquots it descends from if any, the aliquot, Record used up), title "Record used up", the introduction ("Record that nothing is left of the aliquot: it was used in tests, or sent to be tested elsewhere. Say which in the reason. Nothing more is recorded on it afterwards."), the form and **Cancel** / **Record used up**. With JavaScript the form opens in the shared form dialog (small).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record used up** | Always | Analyst, Quality | Saves, shows "<identifier> recorded as used up." and returns to the aliquot record; refusals appear as an error summary (status 422) |
| **Cancel** | Always | Analyst, Quality | Returns to the aliquot record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | `AliquotCustody.reason`, `AuditEvent.reason` | Text, max 2000 | Yes | Where the aliquot went |

## Rules and hidden logic

- **Effect**: one custody record (kind Used up, from the place it was in) and event `aliquot.used_up` are written together. Not a signature: no PIN is asked.
- **Refusal**: "Aliquot <id> was <used up, disposed of or withdrawn>."
- **Left of what it was taken from**: unchanged; the aliquot still counts as taken.
- The aliquot no longer counts as held at its place, so that place may be retired.

## Related pages

- Aliquot record (opened from here and returned to)
