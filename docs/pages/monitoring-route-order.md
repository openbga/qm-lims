---
title: Change order of route points
urls: monitoring:route_order
views: monitoring.plan_views.route_order
templates: catalog/form.html
models: monitoring.Stop, monitoring.Route, core.AuditEvent
reviewed: 2026-12-01
summary: Give each point of a sampling route a new place in the order it is sampled. Quality only, while the route is in use.
---

## Common tasks

### Change the order

1. Give each point its place in the numbered fields: 1 is sampled first.
2. Enter the [[Reason for change]] and select [[Change order]]. You return to the route.

### Leave the order as it is

1. Select [[Cancel]]. Nothing changes.

## Good to know

- A point you move lands on the place you give it, up or down; the others close up around it.
- The places need not be 1, 2, 3: they are renumbered from 1 when saved.
- Saving an order that is the same as the present one is refused with "The order is unchanged."
- If a point was added or removed while the page was open, the page refuses and asks you to reload.

## Purpose

Changes the order of the points of a sampling route.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- A retired route gives "CODE is retired: it no longer changes." and returns to the route.

## Layout

- **Header**: title "Change order · CODE", breadcrumbs (Monitoring, Routes, CODE, Change order) and an introduction: "Give each point its place: 1 is sampled first. A point you move lands on the place you give it; the others close up around it."
- **Record** panel: Route.
- **Form sections**: Order (one number for each point, labelled "CODE · name", in the present order) and Change control (Reason for change), with a hidden expected revision. Buttons **Cancel** (to the route) and **Change order**.
- The form opens as a medium dialog. The **Change order** action on the route shows only with two or more points.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Change order** | Route in use | Quality | Saves the order; message "New order of ROUTE saved."; returns to the route |
| **Cancel** | Always | Quality | Returns to the route |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| CODE · name (one for each point) | `Stop.position` | Whole number, 1 or more | Yes | The place of the point; starts as its present place |
| Reason for change | audit event | Text, max 2000 | Yes | Why the order changes; stored in the audit event |
| Expected revision (hidden) | `Route.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Opening**: a route with fewer than two points does not open the form: the route page says "CODE has fewer than two points: nothing to order."
- **Checks on saving** (under lock): you hold the quality role; "A reason is required."; the route is not retired; the revision is unchanged ("Record changed. Reload before saving."); the points are the same as on the page ("The route's points changed. Reload the page."); the new order differs ("The order is unchanged.").
- **Order**: points are sorted by the place given; for the same place, a point moved up goes first, then one left at its present place, then one moved down, then by present place. They are then numbered 1, 2, 3 ...
- **Effect**: the revision rises by 1 and audit event `monitoring_route.reordered` records the points before and after with your reason.

## Related pages

- Sampling route record
- [Sampling routes](/monitoring/routes/)
