---
title: Monitoring points
urls: monitoring:point_list
views: monitoring.views.point_list
templates: ops/list.html
models: monitoring.Point, monitoring.Limits, monitoring.Reading
reviewed: 2026-12-11
summary: Every monitoring point, where a room, surface, person, water or other utility is sampled, with the limits in force and any excursions or trend alerts not yet investigated. Find a point or start a new one.
---

## Common tasks

### Find a point

1. Type a word of the point code, name or area in [[Search]].
2. Narrow the list with [[Status]] or [[Kind]], then apply the filter.
3. Select the point code to open the point.

### See which points need attention

1. Choose [[Excursions not investigated]] in [[Status]] for points with a reading beyond a level or limit that no investigation covers.
2. Choose [[Trend alerts not investigated]] for points with a reading that broke a trend rule and that no investigation covers.
3. Choose [[No approved limits]] for points that cannot take samples yet, or [[Version drafted]] for points whose draft waits for approval.
4. Quality: choose [[Awaiting my approval]] for the drafts you may approve yourself.

### Create a point

1. Select [[New monitoring point]]. It shows only to quality users.
2. Fill in the form that opens. Draft and approve the point's limits afterwards, on the point's page.

## Good to know

- The State column shows excursions first, then trend alerts: a point with readings not yet investigated reads "N excursions (or trend alerts) not investigated" even with limits in force.
- [[In use]] keeps every point that is not retired, including points with no approved limits.
- Samples can be logged only at points that are not retired and have approved limits in force.
- Points are never deleted. A retired point stays in the list and in the filter [[Retired]].
- [[Awaiting my approval]] leaves out drafts you drafted or changed, whatever other roles you hold. A draft not ready to approve, or on a retired point, still shows.

## Purpose

The register of monitoring points. A point is a place the laboratory samples: the air or surfaces of a room, personnel, a water outlet, a gas or steam use point. Each point is judged by versions of alert levels and action limits that quality approves.

## Who can use it

- Sign-in required. Roles that can open it: analyst, reviewer, quality, admin and auditor. Others receive 403.
- **New monitoring point** shows to the quality role only. The server checks the role again on the form.

## Layout

- **Section tabs**: Points (current), Routes, Schedules, Samples, Isolates, Excursions, Trend alerts and Investigations. In the sidebar the page sits under Monitoring, in the Work section.
- **Header**: title "Monitoring points", an introduction ("A monitoring point is where a room, surface, person, water or other utility is sampled. Its alert levels and action limits are versions that quality approves; each sample is judged by the version in force when it was taken. A reading beyond an alert level or an action limit is an excursion, and one that breaks a trend rule of its version raises a trend alert, for quality to investigate.") and the **New monitoring point** button.
- **Filter**: Search, Status, Kind.
- **Table** columns: Point (code link with the name beneath, sortable), Area (sortable), Kind, Classification, Limits, Last sample (sortable), State. Kind, Classification and Last sample give way first on narrow screens. **Columns** chooses which columns show.
- **Empty states**: "No records yet" ("Quality creates a point for each place the laboratory's monitoring plan samples: a room's air or surfaces, gloves and gowns, a water outlet or a gas use point.") with **New monitoring point** for quality; "Nothing matches these filters" when a filter excludes everything.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New monitoring point** | Quality role | Quality | Opens the New monitoring point form |
| Point code | Each row | Any reader | Opens the point |
| Limits (v1, v2 ...) | The point has limits in force | Any reader | Opens that limits version |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, max 100 | No | Matches point code, name and area (contains, any case) |
| Status | — | All, In use, Excursions not investigated, Trend alerts not investigated, No approved limits, Version drafted, Awaiting my approval, Retired | No | Keeps points that are not retired, with readings no investigation covers, with trend alerts no investigation covers, with no approved version, with a draft version, with a draft version you may approve, or retired |
| Kind | `Point.kind` | All, Air, active sampling, Air, settle plate, Surface, Personnel, Airborne particles, Water, Compressed gas, Clean steam, Other | No | Keeps one kind |
| Point | `Point.code`, `name` | Code, with the name beneath | — | Identifier |
| Area | `Point.area` | Text | — | The room or area, water loop or gas system |
| Kind | `Point.kind` | Label | — | What is sampled |
| Classification | `Limits.classification` | Text | — | Grade, class or zone of the limits in force; empty when none |
| Limits | `Limits.version` | v1, v2 ... | — | The approved version in force now; empty when none |
| Last sample | `Sample.taken_at` | Date and time | — | When the newest sample of the point was taken |
| State | — | Status label | — | "Retired" (neutral), "N excursions not investigated" (red), "N trend alerts not investigated" (amber), "No approved limits" (neutral) or "In use" (green) |

## Rules and hidden logic

- **State shown**: Retired first; then excursions not investigated (current readings beyond an alert level or action limit that no investigation covers); then trend alerts not investigated (readings that broke a trend rule of their limits version and that no investigation covers); then No approved limits when no version is in force now; otherwise In use.
- **Status filter**: Excursions not investigated, Trend alerts not investigated, No approved limits (no approved version at all, so also retired points that never had one) and Version drafted work from the record each time.
- **Awaiting my approval**: keeps the points with a draft version of limits that you may approve: you hold the quality role on an active account, and you neither drafted the version nor changed it (its classification and basis, its lines or its trend rules). Holding other roles too does not lift this. Other roles, and inactive accounts, get an empty list. Refusals that apply to every approver are not applied here: a draft with no lines or a line problem, or a draft on a retired point, still shows, and its approval page says why it cannot be signed. The quality dashboard counts the same rows.
- **Order and paging**: by point code by default; sort by Point, Area or Last sample. Paged on the server.
- **Filters**: held in the address, so a filtered list can be bookmarked. An unknown filter value gives no filter.
- **Permissions**: reading is open to the five roles above. Admin status alone gives no action.

## Related pages

- New monitoring point
- Monitoring point record (each row)
- [Monitoring samples](/monitoring/samples/)
- [Excursions](/monitoring/excursions/)
- [Trend alerts](/monitoring/trend-alerts/)
- [Excursion investigations](/monitoring/investigations/)
