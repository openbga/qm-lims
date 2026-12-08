---
title: Withdraw aliquot
urls: sampling:aliquot_withdraw
views: sampling.aliquot_views.aliquot_withdraw
templates: catalog/form.html
models: sampling.AliquotCustody, sampling.SampleAliquot, core.AuditEvent
reviewed: 2026-12-08
summary: Withdraw an aliquot recorded in error, before it was moved. Its quantity counts as left of what it was taken from again; the record stays, marked withdrawn.
---

## Common tasks
### Withdraw an aliquot recorded in error
1. Write in [[Reason]] what was wrong with the record.
2. Select [[Withdraw aliquot]]. The aliquot record opens, marked Withdrawn.
### Back out
1. Select [[Cancel]]. Nothing is recorded.

## Good to know
- Withdraw only when the aliquot was never taken or was entered wrongly. A real aliquot that is gone is recorded used up or disposed of.
- You cannot withdraw an aliquot that was moved, that a test used, that another aliquot was taken from, or that an excursion awaiting review found. Withdraw the use or that aliquot first.
- The quantity counts as left of the sample, or of the aliquot it was taken from, again. The number is not reused.
- Record a correct aliquot afterwards if one was taken.

## Purpose

Correct an aliquot recorded in error without erasing it.

## Who can use it

- Sign-in required. Analyst or Quality roles; others receive 403. An unknown aliquot returns 404.
- An account holding only the Admin role is refused (403).
- An aliquot that already ended, was moved, was used by a test, has an aliquot taken from it, or was found by an excursion awaiting review returns you to its record with an error.

## Layout

- Breadcrumbs (Samples, the sample, the aliquots it descends from if any, the aliquot, Withdraw), title "Withdraw", the introduction ("Withdraw an aliquot that was recorded in error, before it was moved. Its quantity counts as left of what it was taken from again; the record stays, marked withdrawn. Record a correct aliquot afterwards if one was taken."), the form and **Cancel** / **Withdraw aliquot** (danger style). With JavaScript the form opens in the shared form dialog (small).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Withdraw aliquot** | Always | Analyst, Quality | Saves, shows "<identifier> withdrawn." and returns to the aliquot record; refusals appear as an error summary (status 422) |
| **Cancel** | Always | Analyst, Quality | Returns to the aliquot record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | `AliquotCustody.reason`, `AuditEvent.reason` | Text, max 2000 | Yes | What was recorded in error |

## Rules and hidden logic

- **Refusals**: "Aliquot <id> was <used up, disposed of or withdrawn>.", "Aliquot <id> was moved, so it exists: record it used up or dispose of it.", "<T-n> used aliquot <id>, so it exists: record it used up or dispose of it." (while a test's use of it stands; a withdrawn use does not count), "Aliquot <child> was taken from aliquot <id>, so it exists: record it used up or dispose of it." (while an aliquot taken from it stands; a withdrawn one does not count) and "<EXC-n> awaits review and found aliquot <id>: it is withdrawn only once the excursion is reviewed."
- **Effect**: one custody record (kind Withdrawn) and event `aliquot.withdrawn` are written together. Not a signature: no PIN is asked.
- **Afterwards**: the quantity is no longer deducted from what is left of the sample, or of the aliquot it was taken from; the aliquot does not count as held at its place, and a storage excursion no longer lists it.

## Related pages

- Aliquot record (opened from here and returned to)
