---
title: Record visual examination
urls: stability:reserve_examine
views: stability.storage_views.reserve_examine
templates: ops/form.html
models: stability.ReserveSample, stability.ReserveExamination, stability.Hold, core.AuditEvent
reviewed: 2026-12-04
summary: Record the visual examination of a reserve sample for evidence of deterioration, or that it was not examined and why. Evidence of deterioration places an investigation hold on the reserve.
---

## Common tasks
### Record an examination with no finding
1. Check [[Examined on]], prefilled with today, and choose [[No evidence of deterioration]] in [[Finding]].
2. Select [[Record examination]]. The next examination falls due a year later.
### Record evidence of deterioration
1. Choose [[Evidence of deterioration]] in [[Finding]] and describe what was seen in [[Observations]].
2. Select [[Record examination]]. An investigation hold is placed on the reserve sample.
### Record that it was not examined
1. Choose [[Not examined]] in [[Finding]] and give the reason in [[Observations]].
2. Select [[Record examination]].
## Good to know
- Evidence of deterioration places an investigation hold at once. It blocks the reserve's disposal until a quality user who did not place it releases it.
- The examination is made without opening what would affect the sample's integrity. Nothing here checks how you examined it.
- A year recorded as not examined still counts for the schedule: the next one falls due a year after that date.
- An examination cannot be edited or removed.

## Purpose

Keep the yearly visual examination of a reserve sample on record, with its finding and any hold it caused.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403. An unknown reserve returns 404.
- An account holding only the Admin role is refused (403). Admin plus a role listed here has exactly that role's authority.

## Layout

- Breadcrumbs (Reserve samples, the reserve, Record examination), title "Record examination", the introduction ("Examine the reserve sample for evidence of deterioration without opening what would affect its integrity. Evidence of deterioration places an investigation hold on it. A year it is not examined is recorded with the reason."), the form and a **Cancel** / submit row. With JavaScript the form opens in the shared form dialog (medium).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record examination** | Always | Analyst, Quality | Saves and returns to the reserve record with "Visual examination recorded."; for evidence of deterioration the warning "Evidence of deterioration recorded; HOLD-n placed for its investigation." |
| **Cancel** | Always | Any | Returns to the reserve record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Examined on | `ReserveExamination.examined_on` | Date, prefilled with today | Yes | The day of the examination |
| Finding | `ReserveExamination.finding` | No evidence of deterioration / Evidence of deterioration / Not examined | Yes | The outcome |
| Observations | `ReserveExamination.observations` | Text, max 2000 | For the last two findings | What was seen, or why it was not examined |

## Rules and hidden logic

- **Validations**: "The examination date cannot be in the future."; "The examination date cannot be before the reserve was retained."; for evidence of deterioration "Describe the evidence of deterioration."; for not examined "Say why the reserve sample was not examined."
- **Disposed reserve**: refused with "Reserve sample <id> was disposed of; nothing more is recorded on it."
- **Hold**: for evidence of deterioration, an active investigation hold on the reserve (and its lot) is placed in the same transaction, with a reason naming the reserve, the date and your observations, and is linked from the examination. Place and release rules are those of holds: the placer cannot release it. While the lot is in quarantine, its revision rises so an open QC disposition page goes stale.
- **Schedule**: a reserve examined yearly is due twelve months after its latest examination (any finding), or after the day it was retained when none was recorded.
- **Effect**: examination record, the reserve's revision rises by 1, and audit events `hold.placed` (when a hold is placed) and `reserve.examined`, together.
- Not a signature: no PIN is asked.

## Related pages

- Reserve sample record (opened from here and returned to)
- [Holds](/stability/holds/)
