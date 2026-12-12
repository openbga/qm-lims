---
title: Sampling routes
urls: monitoring:route_list
views: monitoring.plan_views.route_list
templates: ops/list.html
models: monitoring.Route, monitoring.Stop, monitoring.Schedule
reviewed: 2026-12-02
summary: Sampling rounds: points sampled together, in the order they are sampled, with how many have a sample due now. Find a route and open it, or create one. Quality creates routes.
---

## Common tasks

### Find a route

1. Type a word of the route code or name in [[Search]].
2. Narrow the list with [[Status]] and apply the filter.
3. Select the route code to open the route.

### See which routes have samples due

1. Read the [[Due now]] column: the number of points of the route with a sample due now.
2. Open the route and select [[Log samples]]. It shows to analysts.

### Create a route

1. Select [[New route]]. It shows only to quality users.
2. Fill in the form that opens, then add the route's points on its page.

## Good to know

- Route codes are fixed once created, and two routes cannot share a code, whatever the letter case.
- A point can be on several routes. Its schedules, samples and limits belong to the point, not to the route.
- Routes are never deleted. A retired route stays in the list and in the filter [[Retired]].
- [[Due now]] counts points with a schedule in use whose current period has no sample yet.

## Purpose

The register of sampling routes: a sampling round through a room or along a water loop, with its points in the order they are sampled.

## Who can use it

- Sign-in required. Roles that can open it: analyst, reviewer, quality, admin and auditor. Others receive 403.
- **New route** shows to the quality role only. The server checks the role again on the form.

## Layout

- **Section tabs**: Points, Routes (current), Schedules, Samples, Isolates, Excursions, Trend alerts and Investigations.
- **Header**: title "Sampling routes", an introduction ("Points sampled together, in the order they are sampled: a sampling round through a room or along a water loop. The samples of a route are logged in one go.") and the **New route** button.
- **Filter**: Search, Status.
- **Table** columns: Route (code link with the name beneath, sortable), Points, Due now, State. **Columns** chooses which columns show.
- **Empty states**: "No records yet" ("Quality creates a route for each sampling round and adds its points in the order they are sampled.") with **New route** for quality; "Nothing matches these filters".

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New route** | Quality role | Quality | Opens the New route form |
| Route code | Each row | Any reader | Opens the route |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, max 100 | No | Matches route code and name (contains, any case) |
| Status | — | All, In use, Retired | No | Keeps routes in use or retired |
| Route | `Route.code`, `name` | Code, name beneath | — | Identifier |
| Points | `Stop` | Count | — | Points on the route |
| Due now | — | Count, empty for none | — | Points with a schedule in use whose period under way has no sample yet |
| State | `Route.retired_at` | "In use" (green) or "Retired" | — | Whether the route still changes and takes samples |

## Rules and hidden logic

- **Order and paging**: by route code; sort by Route. Paged on the server.
- **Filters**: held in the address. An unknown filter value gives no filter.
- **Permissions**: reading is open to the five roles above. Admin status alone gives no action.

## Related pages

- New route
- Sampling route record (each row)
- [Sampling schedules](/monitoring/schedules/)
- [Monitoring points](/monitoring/)
