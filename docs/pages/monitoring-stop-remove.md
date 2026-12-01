---
title: Remove point from route
urls: monitoring:stop_remove
views: monitoring.plan_views.stop_remove
templates: catalog/form.html
models: monitoring.Stop, monitoring.Route, core.AuditEvent
reviewed: 2026-12-01
summary: Take a monitoring point off a sampling route. Quality only, while the route is in use. The point, its schedules and its samples are unchanged.
---

## Common tasks

### Remove a point

1. Check the [[Route]], [[Point]] and [[Place]] shown.
2. Enter the [[Reason for change]] and select [[Remove point]]. You return to the route.

### Keep the point on the route

1. Select [[Cancel]]. Nothing changes.

## Good to know

- Only the place on the route is removed. The point, its schedules and its samples stay as they are.
- The points after it move up by one, so the order has no gap.
- You can add the point to the route again later.
- If someone else changed the route while the page was open, the page refuses with "Record changed. Reload before saving."

## Purpose

Removes a point from a sampling route.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- A retired route gives "CODE is retired: it no longer changes." and returns to the route. A point that is not on the route gives 404.

## Layout

- **Header**: title "Remove point · POINT", breadcrumbs (Monitoring, Routes, CODE, Remove point) and an introduction: "The point leaves the route; the point, its schedules and its samples are unchanged."
- **Record** panel: Route, Point, Place.
- **Form**: Reason for change, with a hidden expected revision. Buttons **Cancel** (to the route) and **Remove point**.
- The form opens as a small dialog.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Remove point** | Route in use | Quality | Removes it; message "POINT removed from ROUTE."; returns to the route |
| **Cancel** | Always | Quality | Returns to the route |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason for change | audit event | Text, max 2000 | Yes | Why the point is removed; stored in the audit event |
| Expected revision (hidden) | `Route.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Checks on saving** (under lock): you hold the quality role; "A reason is required."; the route is not retired; the revision is unchanged ("Record changed. Reload before saving."); the point is still on the route ("That point is no longer on the route. Reload the page.").
- **Effect**: the stop is deleted, the later points move up, the revision rises by 1 and audit event `monitoring_route.point_removed` records the points before and after with your reason.

## Related pages

- Sampling route record
- [Sampling routes](/monitoring/routes/)
