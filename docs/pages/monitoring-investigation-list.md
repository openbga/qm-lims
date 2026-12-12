---
title: Excursion investigations
urls: monitoring:investigation_list
views: monitoring.views.investigation_list
templates: ops/list.html
models: monitoring.Investigation, monitoring.Covered, monitoring.CoveredTrend, monitoring.Point
reviewed: 2026-12-02
summary: Every excursion investigation: the points, excursions and trend alerts it covers, whether it is open or concluded and its outcome. Find one or see which are still open, or open a new one.
---

## Common tasks

### Find an investigation

1. Type an EI number, a quality-system reference or a point code in [[Search]].
2. Narrow the list with [[Status]] or [[Outcome]], then apply the filter.
3. Select the EI number to open the investigation.

### See what is still open

1. Choose [[Open]] in [[Status]].

### Open an investigation

1. Select [[New investigation]]. It shows only to quality users.
2. Choose the excursions and trend alerts on the form that opens.

## Good to know

- One investigation can cover excursions and trend alerts of several points that may share a cause, such as one room or one water loop.
- An excursion or trend alert is covered by one investigation at most.
- Outcome stays empty while the investigation is open.
- A concluded investigation never changes, and investigations are never deleted.

## Purpose

The register of excursion investigations, newest opened first.

## Who can use it

- Sign-in required. Roles that can open it: analyst, reviewer, quality, admin and auditor. Others receive 403.
- **New investigation** shows to the quality role only.

## Layout

- **Section tabs**: Points, Routes, Schedules, Samples, Isolates, Excursions, Trend alerts and Investigations (current).
- **Header**: title "Excursion investigations", an introduction ("Each investigation looks into excursions and trend alerts that may share a cause: the laboratory and sampling check, the microorganisms identified, the cause, the products and lots affected and the actions, concluded with a signature by a quality person who recorded none of it and none of the samples' data.") and the **New investigation** button.
- **Filter**: Search, Status, Outcome.
- **Table** columns: Investigation (EI-n link), Points (the first point code, with "and N more" beneath when several), Excursions, Trend alerts, Opened (sortable), Opened by, Quality-system reference, State. Excursions, Trend alerts, Opened by and Quality-system reference give way first on narrow screens. **Columns** chooses which columns show.
- **Empty states**: "No records yet" ("Quality opens an investigation from the excursions and trend alerts not yet investigated.") with **New investigation** for quality; "Nothing matches these filters" when a filter excludes everything.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New investigation** | Quality role | Quality | Opens the New investigation form |
| EI number | Each row | Any reader | Opens the investigation |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, max 100 | No | Matches the EI number (EI-12 or 12), the quality-system reference and the code of a point whose excursion or trend alert it covers |
| Status | `Investigation.state` | All, Open, Concluded | No | Keeps one state |
| Outcome | `Investigation.outcome` | All, Confirmed, Not confirmed | No | Keeps one concluded outcome |
| Investigation | `Investigation.pk` | EI-n | — | Identifier |
| Points | `Covered.reading`, `CoveredTrend.reading` | Code, "and N more" | — | The points of the excursions and trend alerts covered; the first code is the lowest in order |
| Excursions | — | Count | — | Excursions covered |
| Trend alerts | — | Count | — | Trend alerts covered |
| Opened, Opened by | `opened_at`, `opened_by` | Date and time, person | — | When and by whom |
| Quality-system reference | `quality_reference` | Text | — | The deviation, investigation or CAPA record |
| State | `state`, `outcome` | "Open" (amber), "Confirmed" (red), "Not confirmed" (green) | — | Open, or the concluded outcome |

## Rules and hidden logic

- **Order and paging**: newest opened first by default; sort by Opened. Paged on the server.
- **Filters**: held in the address. An unknown filter value gives no filter.
- **Permissions**: reading is open to the five roles above. Admin status alone gives no action.

## Related pages

- New investigation
- Excursion investigation record (each row)
- [Excursions](/monitoring/excursions/) and [Trend alerts](/monitoring/trend-alerts/)
