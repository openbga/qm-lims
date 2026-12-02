---
title: Trend alerts
urls: monitoring:trend_list
views: monitoring.views.trend_list
templates: ops/list.html
models: monitoring.Reading, monitoring.Sample, monitoring.Point, monitoring.Limits, monitoring.CoveredTrend, monitoring.Investigation
reviewed: 2026-12-02
summary: Every monitoring reading that broke a trend rule of its limits version, what each rule found and the investigation that covers it. See what no investigation covers yet, or open an investigation.
---

## Common tasks

### See what is not investigated

1. Choose [[Not investigated]] in [[Status]] and apply the filter.
2. Select [[New investigation]] to open an investigation of them. It shows only to quality users.

### Find a trend alert

1. Type a word of the point code, area or parameter in [[Search]].
2. Narrow the list with [[Kind]] or [[Status]].
3. Select the sample number to open the sample.

### See which samples a rule counted

1. Read [[Rules broken]] for what each rule found.
2. Read [[Samples counted]] for the samples of the pattern, then open one from its own list.

## Good to know

- An alert is worked out from the readings as they stand. A correction, a late reading or a late-logged sample can add or remove one that no investigation covers.
- An alert an investigation covers keeps what was found when it was added, even if the readings read again would no longer raise it.
- Trend rules are set on a draft of a point's limits and apply to samples taken once another quality person approves it.
- Alerts not investigated also appear on the Reminders page.

## Purpose

The register of trend alerts: readings that completed the pattern of a trend rule of the limits version that judged their sample.

## Who can use it

- Sign-in required. Roles that can open it: analyst, reviewer, quality, admin and auditor. Others receive 403.
- **New investigation** shows to the quality role only. The server checks the role again on the form.

## Layout

- **Section tabs**: Points, Routes, Schedules, Samples, Isolates, Excursions, Trend alerts (current) and Investigations.
- **Header**: title "Trend alerts", an introduction ("Every reading that broke a trend rule of its sample's limits version, with what each rule found and the investigation that covers it. Alerts are worked out from the readings as they stand; one an investigation covers keeps what it covered. Each rule is judged for each parameter separately, and for samples at rest and in operation separately, in the order the samples were taken.") and the **New investigation** button.
- **Filter**: Search, Status, Kind.
- **Table** columns: Sample (MS-n link), Point (code link with the area beneath, sortable), Parameter, Reading (with its level beneath), Taken (sortable), Rules broken, Samples counted (gives way first on narrow screens) and Investigation. **Columns** chooses which columns show.
- **Empty states**: "No records yet" ("No reading breaks a trend rule. Quality sets trend rules on a draft of a point's limits; they apply once another quality person approves it.") with **New investigation** for quality; "Nothing matches these filters" when a filter excludes everything.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New investigation** | Quality role | Quality | Opens the New investigation form; with no excursion or trend alert waiting it returns to the Excursions list with "No excursion or trend alert is waiting for an investigation." |
| Sample number | Each row | Any reader | Opens the sample |
| Point code | Each row | Any reader | Opens the point |
| Investigation (EI-n) | The alert is covered | Any reader | Opens the investigation |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, max 100 | No | Matches point code, point area, parameter name and parameter code (contains, any case) |
| Status | — | All, Not investigated, Under investigation, Investigated | No | Keeps alerts no investigation covers, covered by an open investigation, or covered by a concluded one |
| Kind | `Point.kind` | All and the point kinds | No | Keeps one kind of point |
| Reading | `Reading.qualifier`, `value`, `level` | Optional < or >, decimal, unit | — | The value as reported, with "Beyond the action limit" or "Beyond the alert level" beneath when it is an excursion |
| Rules broken | `CoveredTrend.findings` | Text | — | What each rule broken found, for example "3 excursions within 30 days (the rule: 3)" |
| Samples counted | — | MS-n list | — | The samples of the pattern each rule asks for (its last N, though the text gives the whole run or count), oldest first |
| Investigation | `CoveredTrend.investigation` | "Not investigated" (amber) or a link | — | Whether and where it is investigated: "Under investigation in EI-n" or "Investigated in EI-n" |

## Rules and hidden logic

- **Rows**: the readings that complete the pattern of a rule of their own sample's limits version, plus every alert an investigation covers. Only current readings count (no correction replaces them), by sample, parameter and occupancy, in the order the samples were taken.
- **Order and paging**: newest sample first by default; sort by Point or Taken. Paged on the server.
- **Filters**: held in the address. An unknown filter value gives no filter.
- **Permissions**: reading is open to the five roles above. Admin status alone gives no action.
- **Nothing is stored** until an investigation covers an alert.

## Related pages

- New investigation
- Monitoring sample record (each row)
- [Monitoring points](/monitoring/)
- [Excursions](/monitoring/excursions/)
- [Excursion investigations](/monitoring/investigations/)
- [Reminders](/planning/reminders/), which lists trend alerts not investigated
