---
title: New sampling route
urls: monitoring:route_new
views: monitoring.plan_views.route_new
templates: catalog/form.html
models: monitoring.Route, core.AuditEvent
reviewed: 2026-12-01
summary: Create a sampling route, a round of points sampled in order. Quality only. Its code, name and description are fixed; its points and their order change while it is in use.
---

## Common tasks

### Create a route

1. Enter the [[Code]] and the [[Name]]. Describe where the round starts and what the sampler needs in [[Description]].
2. Enter the [[Reason]] and select [[Create route]]. The route opens so you can add its points.

### Leave without creating

1. Select [[Cancel]]. Nothing is created.

## Good to know

- The code, name and description cannot be changed later, and two routes cannot share a code, whatever the letter case.
- A new route has no points. Add them on the route's page, in the order they are sampled.
- A route is never deleted. When the round is no longer sampled, retire it from its page.
- The code allows letters, digits, dots, hyphens and underscores, starting with a letter or digit.

## Purpose

Creates a sampling route.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.

## Layout

- **Header**: title "New route", breadcrumbs (Monitoring, Routes, New route) and an introduction: "A route's code, name and description are fixed once created; its points and their order change while it is in use."
- **Form sections**: Route (Code, Name, Description) and Change control (Reason). Buttons **Cancel** (to the route list) and **Create route**.
- The form opens as a medium dialog.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Create route** | Always | Quality | Creates the route; message "Route CODE created. Add its points next."; opens the route |
| **Cancel** | Always | Quality | Returns to the route list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Code | `Route.code` | Text, max 40 | Yes | The route's code, as on the laboratory's sampling plan. It cannot be changed later |
| Name | `Route.name` | Text, max 160 | Yes | The round, in a few words |
| Description | `Route.description` | Text, max 4000 | No | What whoever samples the route needs to know: where it starts, the gowning or equipment, when it is sampled |
| Reason | audit event | Text, max 2000 | Yes | Why the route is created; stored in the audit event |

## Rules and hidden logic

- **Checks on saving**: you hold the quality role; "A reason is required."; the code is not used by another route, whatever the letter case ("A route has this code."); the code uses letters, digits, dots, hyphens and underscores, starting with a letter or digit.
- **Effect**: the route is created in use at revision 1 and audit event `monitoring_route.created` records it with your reason.
- **Database guards**: a route is never deleted, and what it is (code, name, description) never changes.

## Related pages

- [Sampling routes](/monitoring/routes/)
- Sampling route record (opens after saving)
