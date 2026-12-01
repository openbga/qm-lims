---
title: Add point to route
urls: monitoring:stop_add
views: monitoring.plan_views.stop_add
templates: catalog/form.html
models: monitoring.Stop, monitoring.Route, monitoring.Point, core.AuditEvent
reviewed: 2026-12-01
summary: Add a monitoring point to a sampling route, at the end or at a chosen place in the order. Quality only, while the route is in use.
---

## Common tasks

### Add a point

1. Choose the [[Point]]. Only points in use with approved limits are offered.
2. Enter the [[Place in the order]], or leave it empty to add the point at the end.
3. Enter the [[Reason for change]] and select [[Add point]]. You return to the route.

### Leave without adding

1. Select [[Cancel]]. Nothing changes.

## Good to know

- A point can be on a route only once, and on several routes.
- Giving a place moves the points from there on down by one; the others keep their order.
- If someone else changed the route while the page was open, the page refuses with "Record changed. Reload before saving."
- A retired route no longer changes: the page refuses and returns to the route.

## Purpose

Adds a point to a sampling route.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- A retired route gives "CODE is retired: it no longer changes." and returns to the route.

## Layout

- **Header**: title "Add point · CODE", breadcrumbs (Monitoring, Routes, CODE, Add point) and an introduction: "A point is on a route once; it can be on several routes."
- **Record** panel: Route, Points (the codes of the route's points in order).
- **Form sections**: Point (Point, Place in the order) and Change control (Reason for change), with a hidden expected revision. Buttons **Cancel** (to the route) and **Add point**.
- The form opens as a medium dialog.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Add point** | Route in use | Quality | Adds the point; message "POINT added to ROUTE."; returns to the route |
| **Cancel** | Always | Quality | Returns to the route |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Point | `Stop.point` | Choice (search) of "code · name · area" | Yes | A point in use with approved limits |
| Place in the order | `Stop.position` | Whole number, 1 or more | No | 1 is sampled first. Empty adds it at the end |
| Reason for change | audit event | Text, max 2000 | Yes | Why the point is added; stored in the audit event |
| Expected revision (hidden) | `Route.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Opening**: a route that already has 100 points does not open the form: the route page says "A route has at most 100 points."
- **Locks**: the route, then the point chosen, so a point retired meanwhile is refused.
- **Checks on saving** (under lock): you hold the quality role; "A reason is required."; the route is not retired; the revision is unchanged ("Record changed. Reload before saving."); a point is chosen ("Choose a point."); it is not retired ("CODE is retired."); it is not already on the route ("CODE is already on ROUTE."); the route has fewer than 100 points ("A route has at most 100 points."); the place is from 1 to one more than the number of points ("Enter a place from 1 to N.").
- **Effect**: the point takes its place, the later points move down, the revision rises by 1 and audit event `monitoring_route.point_added` records the points before and after with your reason.

## Related pages

- Sampling route record
- [Sampling routes](/monitoring/routes/)
