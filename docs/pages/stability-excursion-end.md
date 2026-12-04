---
title: Record end of storage excursion
urls: stability:excursion_end
views: stability.excursion_views.excursion_end
templates: ops/form.html
models: stability.StorageExcursion, core.AuditEvent
reviewed: 2026-12-04
summary: Record when a storage location was back within its condition, for an excursion that was still going on. Recorded once. Analysts, reviewers and quality users.
---

## Common tasks

### Record the end

1. Enter when the location was back within its condition in the Ended field.
2. Enter [[How the end is known]], for example what the monitoring record shows.
3. Select [[Record end]]. The record opens and shows the end.

### Back out

1. Select [[Cancel]]. The excursion stays as it was.

## Good to know

- The end is recorded once and cannot be changed. Check the monitoring record before you enter it.
- Whoever records the end cannot review the excursion afterwards: another quality person concludes it.
- An end that would overlap another excursion at the same location is refused, with that excursion named.
- Review of an excursion cannot start before its end is recorded.

## Purpose

Add the end to an excursion recorded while it was still going on, so that quality can review it.

## Who can use it

- Sign-in required. Roles: Analyst, Reviewer, Quality; others, and an account holding only Admin, receive 403. An unknown excursion returns 404.

## Layout

- Breadcrumbs (Storage excursions, EXC-n, Record end), title "Record end", the introduction ("EXC-n at <location> began <time>. Record when the location was back within its condition; the end is recorded once."), the form, **Cancel** and **Record end**. With JavaScript it opens in the shared form dialog (small).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record end** | Always | Analyst, Reviewer, Quality | Records the end, shows "End of EXC-n recorded." and returns to the record; a refusal shows as an error summary (status 422) and your entry is kept |
| **Cancel** | Always | Any | Returns to the excursion record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Ended (time zone) | `StorageExcursion.ended_at` | Date and time | Yes | When the location was back within its condition |
| How the end is known | `AuditEvent.reason` | Text, max 2000 | Yes | For example: the monitoring record shows the temperature back within the condition from this time |
| Expected revision (hidden) | `StorageExcursion.revision` | Integer | Yes | The revision shown when the page opened |

## Rules and hidden logic

- **Preconditions**, checked again under locks on the location and the excursion: the excursion is awaiting review ("This excursion is no longer awaiting review."); the revision still matches ("The excursion changed since you opened it. Reload and review it."); no end is recorded yet ("The end of this excursion is already recorded.").
- **Times**: "Record the end once it has happened; leave it empty meanwhile."; "The excursion ends after it begins."; and "EXC-n at <code> already covers part of this time. Record one excursion for one time outside the condition." for an overlap with another excursion that was not withdrawn.
- **Effect**: the end, who recorded it and when are set, the revision rises by 1 and the audit event `excursion.ended` is written with your reason, in one transaction. Not a signature: no PIN is asked.
- **Independence**: the person who records the end cannot conclude or withdraw the excursion.

## Related pages

- Storage excursion record (where this is opened and where you return)
- [Storage excursions](/stability/excursions/)
