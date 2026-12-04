---
title: Change examination plan
urls: stability:reserve_plan
views: stability.storage_views.reserve_plan
templates: ops/form.html
models: stability.ReserveSample, core.AuditEvent
reviewed: 2026-12-04
summary: Change whether a retained reserve sample is examined visually every year, as the laboratory's selection of lots changes. Quality users only; the change is audited with its reason.
---

## Common tasks
### Stop examining a reserve yearly
1. Choose [[Not examined yearly]] in [[Visual examination]].
2. Enter [[Why it is not examined yearly]] and a [[Reason for the change]], then select [[Change plan]].
### Examine a reserve yearly again
1. Choose [[Every year]], enter a [[Reason for the change]] and select [[Change plan]].
## Good to know
- The examinations already recorded stay as they are. The next one is due twelve months after the latest, or after the day the reserve was retained.
- Choosing the plan the reserve already has is refused with "The examination plan is already as chosen."
- If the reserve changed after you opened the form (a move, withdrawal or examination), reload it: "Record changed. Reload and review before changing it."
- A reserve sample that was disposed of keeps its plan; the change is refused.

## Purpose

Keep a reserve's yearly visual examination in line with the lots the laboratory selects for it, or record why a reserve is no longer examined, without changing anything else that was retained.

## Who can use it

- Sign-in required. Role: Quality; others receive 403. An unknown reserve returns 404.
- An account holding only the Admin role is refused (403). Admin plus Quality has exactly Quality's authority.
- The action **Change examination plan** shows under More on the reserve record to quality users while the reserve is retained.

## Layout

- Breadcrumbs (Reserve samples, the reserve identifier, Change examination plan), title "Change examination plan", the introduction ("Whether this reserve sample is examined visually every year, as the laboratory's selection of lots changes. Its examinations so far stay as recorded; the next one is due twelve months after the latest, or after the day it was retained."), the form and a **Cancel** / submit row. With JavaScript the form opens in the shared form dialog (medium).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Change plan** | Always | Quality | Changes the plan, shows "Examination plan changed." and returns to the reserve record; refusals appear as an error summary (status 422) and your entry is kept |
| **Cancel** | Always | Any | Returns to the reserve record; nothing changes |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Visual examination | `ReserveSample.examination` | Radio: Every year, Not examined yearly | Yes | Prefilled with the current plan. Every year for the lots the laboratory selects (21 CFR 211.170(b) for drug products), unless the examination would affect the sample's integrity |
| Why it is not examined yearly | `ReserveSample.examination_basis` | Text, max 200 | Only for Not examined yearly | Prefilled with the current basis; cleared when Every year is chosen |
| Reason for the change | `AuditEvent.reason` | Text, max 2000 | Yes | Kept with the audit event of the change |
| Expected revision (hidden) | `ReserveSample.revision` | Integer | Yes | The revision shown when the form opened |

## Rules and hidden logic

- Not examined yearly without a basis is refused with "Say why this reserve sample is not examined yearly."
- The lot and the reserve are locked; a reserve that was disposed of is refused ("Reserve sample <id> was disposed of; nothing more is recorded on it."), and a changed revision is refused as stale.
- The change advances the reserve's revision, so a disposal page opened before it is refused as stale, and writes the audit event "reserve.examination_changed" with the plan before and after and your reason.
- The database allows a retained reserve's examination plan to change and refuses any change to the quantity, test set, container, place it was put, lot or date it was retained.

## Related pages

- Reserve sample record (opened from here and returned to)
- [Reserve samples](/stability/reserves/)
