---
title: Excursions
urls: monitoring:excursion_list
views: monitoring.views.excursion_list
templates: ops/list.html
models: monitoring.Reading, monitoring.Sample, monitoring.Point, monitoring.Covered, monitoring.Investigation
reviewed: 2026-12-06
summary: Every current reading beyond an alert level or an action limit, with the investigation that covers it. See what no investigation covers yet, or open an investigation.
---

## Common tasks

### See what is not investigated

1. Choose [[Not investigated]] in [[Status]] and apply the filter.
2. Select [[New investigation]] to open an investigation of them. It shows only to quality users.

### Find an excursion

1. Type a word of the point code, area or parameter in [[Search]].
2. Narrow the list with [[Excursion]], [[Kind]] or [[Status]].
3. Select the sample number to open the sample.

### Follow an excursion to its investigation

1. Read the Investigation column: "Under investigation in EI-n" or "Investigated in EI-n".
2. Select it to open the investigation.

## Good to know

- Only current readings are listed. A reading that was corrected leaves the list and its correction takes its place.
- A reading beyond the action limit calls for an investigation of the cause and of the products made meanwhile. One beyond the alert level calls for a look at whether it is isolated or part of a trend.
- Reviewing the sample does not close an excursion. Only an investigation covers it.
- Excursions not investigated also appear on the Reminders page. Readings that broke a trend rule are on the Trend alerts list.

## Purpose

The register of excursions: readings that are beyond a level or limit of the version that judged their sample.

## Who can use it

- Sign-in required. Roles that can open it: analyst, reviewer, quality, admin and auditor. Others receive 403.
- **New investigation** shows to the quality role only. The server checks the role again on the form.

## Layout

- **Section tabs**: Points, Routes, Schedules, Samples, Isolates, Excursions (current), Trend alerts and Investigations.
- **Header**: title "Excursions", an introduction ("Every current reading beyond an alert level or an action limit, with the investigation that covers it. A reading beyond the action limit calls for an investigation of the cause and of the products made meanwhile; one beyond the alert level, for a look at whether it is isolated or part of a trend.") and the **New investigation** button.
- **Filter**: Search, Status, Excursion, Kind.
- **Table** columns: Sample (MS-n link), Point (code link with the area beneath, sortable), Parameter, Reading, Limits (the alert level and action limit in words), Taken (sortable), Excursion, Investigation. Limits gives way first on narrow screens. **Columns** chooses which columns show.
- **Empty states**: "No records yet" ("No reading is beyond its alert level or action limit.") with **New investigation** for quality; "Nothing matches these filters" when a filter excludes everything.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New investigation** | Quality role | Quality | Opens the New investigation form; with no excursion or trend alert waiting it returns here with "No excursion or trend alert is waiting for an investigation." |
| Sample number | Each row | Any reader | Opens the sample |
| Point code | Each row | Any reader | Opens the point |
| Investigation (EI-n) | The excursion is covered | Any reader | Opens the investigation |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, max 100 | No | Matches point code, point area, parameter name and parameter code (contains, any case) |
| Status | — | All, Not investigated, Under investigation, Investigated | No | Keeps readings no investigation covers, covered by an open investigation, or covered by a concluded one |
| Excursion | `Reading.level` | All, Beyond the action limit, Beyond the alert level | No | Keeps one level |
| Kind | `Point.kind` | All and the point kinds | No | Keeps one kind of point |
| Reading | `Reading.qualifier`, `value` | Optional < or >, decimal, unit | — | The value as reported |
| Limits | `LimitLine.alert`, `action`, `direction` | Words | — | The levels of the line that judged it |
| Excursion | `Reading.level` | "Beyond the action limit" (red), "Beyond the alert level" (amber) | — | How far it went |
| Investigation | `Covered.investigation` | "Not investigated" (red for an action limit, amber for an alert level) or a link | — | Whether and where it is investigated |

## Rules and hidden logic

- **Rows**: current readings (no correction replaces them) whose level is beyond the alert level or the action limit. They count from the moment the reading is recorded, reviewed or not.
- **Order and paging**: newest sample first by default; sort by Point or Taken. Paged on the server.
- **Filters**: held in the address. An unknown filter value gives no filter.
- **Permissions**: reading is open to the five roles above. Admin status alone gives no action.

## Related pages

- New investigation
- Monitoring sample record (each row)
- [Monitoring points](/monitoring/)
- [Trend alerts](/monitoring/trend-alerts/)
- [Excursion investigations](/monitoring/investigations/)
- [Reminders](/planning/reminders/), which lists excursions not investigated
