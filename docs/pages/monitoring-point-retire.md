---
title: Retire monitoring point
urls: monitoring:point_retire
views: monitoring.views.point_retire
templates: catalog/form.html
models: monitoring.Point, monitoring.Schedule, core.AuditEvent
reviewed: 2026-12-01
summary: Retire a monitoring point so no new sample is logged there and no new limits are drafted. Quality only. It also ends the point's schedules. It cannot be undone; samples and their excursions stay.
---

## Common tasks

### Retire a point

1. Check the [[Point]] and [[Area]] shown.
2. Enter the [[Reason]] and select [[Retire point]]. You return to the point.

### Keep the point

1. Select [[Cancel]]. Nothing changes.

## Good to know

- Retirement cannot be undone. To sample the same place again, create a new point with a new code.
- The point's sampling schedules in use end with it, with the reason "The point was retired: ...". Missed samples without a reason still wait for one.
- Samples already logged keep their readings and reviews, and their excursions are still investigated.
- A draft of the point's limits can no longer be approved once the point is retired.
- If someone else changed the point while the page was open, the page refuses with "Record changed. Reload before saving."

## Purpose

Retires a monitoring point.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- A point that is already retired gives "CODE is already retired." and returns to the point.

## Layout

- **Header**: title "Retire point · CODE" and an introduction: "No new sample is logged at a retired point. Its samples keep their readings and reviews, and their excursions are still investigated. Retirement cannot be undone: create a new point to sample here again."
- **Record** panel: Point, Area.
- **Form**: Reason, with a hidden expected revision. Buttons **Cancel** (to the point) and **Retire point**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Retire point** | Point not retired | Quality | Retires; message "CODE retired."; returns to the point |
| **Cancel** | Always | Quality | Returns to the point |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | `Point.retire_reason` | Text, max 2000 | Yes | Why the point is retired; shown on the point and stored in the audit event |
| Expected revision (hidden) | `Point.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Checks on saving** (under lock): the point is not retired; the revision is unchanged ("Record changed. Reload before saving."); "A reason is required."
- **Effect**: the retirement time, person and reason are stored, the revision rises by 1 and audit event `monitoring_point.retired` records the before and after with your reason.
- **Schedules**: each sampling schedule in use at the point ends in the same step, with the end reason "The point was retired: <your reason>" and its own audit event `monitoring_schedule.ended`.
- **After retirement**: logging a sample there is refused ("CODE is retired: it takes no new sample."), drafting limits is refused ("CODE is retired: it takes no new limits.") and a draft cannot be approved. The point drops out of the choices on the New sample form.
- **Database guards**: a retired point cannot be changed or deleted.

## Related pages

- Monitoring point record
- [Monitoring points](/monitoring/)
