---
title: Retire sampling route
urls: monitoring:route_retire
views: monitoring.plan_views.route_retire
templates: catalog/form.html
models: monitoring.Route, core.AuditEvent
reviewed: 2026-12-01
summary: Retire a sampling route so it no longer changes and no samples are logged through it. Quality only. It cannot be undone; the points, schedules and samples stay.
---

## Common tasks

### Retire a route

1. Check the [[Route]] and [[Points]] shown.
2. Enter the [[Reason]] and select [[Retire route]]. You return to the route.

### Keep the route

1. Select [[Cancel]]. Nothing changes.

## Good to know

- Retirement cannot be undone. To sample the same round again, create a new route with a new code.
- The points, their schedules and their samples are unchanged. Points can still be sampled one at a time.
- The route's code stays used: a new route cannot take it.
- If someone else changed the route while the page was open, the page refuses with "Record changed. Reload before saving."

## Purpose

Retires a sampling route.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- A route that is already retired gives "CODE is retired: it no longer changes." and returns to the route.

## Layout

- **Header**: title "Retire route · CODE", breadcrumbs (Monitoring, Routes, CODE, Retire route) and an introduction: "A retired route no longer changes and its samples are no longer logged through it. Its points, their schedules and samples are unchanged. Retirement cannot be undone."
- **Record** panel: Route, Points (the codes in order).
- **Form**: Reason, with a hidden expected revision. Buttons **Cancel** (to the route) and **Retire route** (red).
- The form opens as a small dialog.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Retire route** | Route in use | Quality | Retires it; message "CODE retired."; returns to the route |
| **Cancel** | Always | Quality | Returns to the route |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | `Route.retire_reason` | Text, max 2000 | Yes | Why the route is retired; shown on the route and stored in the audit event |
| Expected revision (hidden) | `Route.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Checks on saving** (under lock): you hold the quality role; "A reason is required."; the route is not retired; the revision is unchanged ("Record changed. Reload before saving.").
- **Effect**: the retirement time, person and reason are stored, the revision rises by 1 and audit event `monitoring_route.retired` records the before and after with your reason.
- **Database guards**: a retired route and its points on it never change again, and the route is never deleted.

## Related pages

- Sampling route record
- [Sampling routes](/monitoring/routes/)
