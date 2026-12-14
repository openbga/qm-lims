---
title: Sampling route record
urls: monitoring:route_detail
views: monitoring.plan_views.route_detail
templates: ops/record.html
models: monitoring.Route, monitoring.Stop, monitoring.Point, monitoring.Schedule, core.AuditEvent
reviewed: 2026-12-14
summary: One sampling route: its points in the order sampled, what is due at each and when each was last sampled. Analysts log the route's samples in one go; quality adds, removes and reorders points and retires the route.
---

## Common tasks

### Log the samples of a round

1. Select [[Log samples]]. It shows to analysts while the route is in use and a point can take a sample.
2. Tick the points sampled and select [[Log samples]] on the form that opens.

### Add a point to the route

1. Select [[Add point]]. It shows to quality while the route is in use.
2. Choose the point and, if it is not last, its place in the order.

### Change the order or remove a point

1. Select [[Change order]] (it shows with two or more points) to give each point a place.
2. Or select [[Remove]] in a point's row to take it off the route.

### Retire the route

1. Open the [[More]] menu and select [[Retire route]]. It shows to quality while the route is in use.

## Good to know

- Removing a point or retiring the route changes nothing at the point: its schedules and samples stay.
- Each change to the points or their order, with your reason, is kept in the history and raises the revision.
- A retired route no longer changes and cannot be used to log samples. It cannot be reopened.
- Points that are retired or have no approved limits stay on the route but are left out of the logging form.

## Purpose

Shows one sampling route with its points in sampling order, and leads to its actions.

## Who can use it

- Sign-in required. Viewing: analyst, reviewer, quality, admin or auditor; others receive 403.
- **Log samples** shows to the analyst role; **Add point**, **Change order**, **Retire route** and the **Remove** links to quality. The server checks the role again on each page. A retired route shows none of them. Admin status alone gives no action.

## Layout

- **Header**: title "Sampling route CODE", the state (In use or Retired), "Revision N" and the action buttons.
- **Notice**: for a retired route "Retired TIME: <reason>."; for a route in use with samples due "Samples due" ("N points of this route with a sample due now.").
- **Details**: Name, Description, Points (the number), Created by, Created.
- **Points, in the order sampled**: Order, Point (code link with the name beneath), Area, Schedules, Last sample, and for quality on a route in use a **Remove** link. Empty: "No point yet."
- **Signatures** and **History**: the audit events of the route.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Log samples** | Route in use; at least one point not retired and with limits in force | Analyst | Opens the Log samples form |
| **Add point** | Route in use | Quality | Opens the Add point form |
| **Change order** | Route in use; two or more points | Quality | Opens the Change order form |
| **Retire route** (under More) | Route in use | Quality | Opens the Retire route form |
| **Remove** (in a row) | Route in use | Quality | Opens the Remove point form |
| Point code | Each row | Any reader | Opens the point |

The header shows one primary action: **Log samples** for an analyst, otherwise **Add point** when the route has no points.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Name, Description | `Route.name`, `description` | Text | — | The round and what the sampler needs to know |
| Points | `Stop` | Count | — | Points on the route |
| Order | `Stop.position` | 1, 2 ... | — | 1 is sampled first |
| Schedules | — | Text | — | Per schedule in use, by occupancy: "in operation: due until DATE", "at rest: next from DATE" and "N missed"; "Retired" for a retired point with none; empty when there is nothing to show |
| Last sample | `Sample.taken_at` | Date and time | — | When the newest sample of the point was taken, in any state |
| Revision | `Route.revision` | Integer | — | Rises with each change of points or order, and on retirement |

## Rules and hidden logic

- Upcoming and due dates beside a point use the laboratory’s date format. The entry form keeps YYYY-MM-DD.
- **State shown**: Retired once retired; otherwise In use.
- **Due**: a point counts as due when a schedule in use at it has a period under way with no sample yet.
- **Retired route**: no point can be added, removed or reordered, and no sample is logged through it. The database refuses these changes.
- **Permissions**: admin status alone gives no action.

## Related pages

- [Sampling routes](/monitoring/routes/)
- Monitoring point record (each point)
- Add point, Change order, Remove point, Retire route, Log samples
