---
title: Trend charts
urls: trending:chart_list
views: trending.views.chart_list
templates: ops/list.html
models: trending.Chart, trending.Limits, catalog.Material
reviewed: 2026-12-02
summary: Every trend chart, of release results by material and stage or of stability results by protocol and condition, with the version in force and any open out-of-trend alerts. Find a chart or see which need attention.
---

## Common tasks

### Find a chart

1. Type a word of the test code, test name, material, protocol or storage condition in [[Search]].
2. Narrow the list with [[Status]] or [[Stage]], then apply the filter.
3. Select the TC number to open the chart.

### See which charts need attention

1. Choose [[Open alerts]] in [[Status]] for charts with results that broke a rule and that no evaluation covers yet.
2. Choose [[No approved version]] for charts that raise no alert yet, or [[Version drafted]] for charts waiting for approval of a draft.

### Create a chart

1. Select [[New trend chart]]. It shows only to quality users.
2. Choose the test and enter a reason on the form that opens. A chart of stability results starts from a study page instead.

## Good to know

- The state shows open alerts first: a chart with no approved version cannot raise an alert, so "No approved limits" or "No approved rules" means nothing is being judged yet.
- Alerts are worked out from the reviewed results each time the page opens; nothing is stored until quality evaluates them.
- The Results column counts every plotted result of the chart, not only the latest ones the chart page draws.
- On a chart of stability results the Material column shows the protocol, storage condition and container closure under the material code. Quality creates those charts from a study.

## Purpose

The register of trend charts. A chart of release results follows one test of one material at one stage; a chart of stability results follows one test at one storage condition of a protocol's studies in one container closure. Each shows whether its reviewed results break the rules quality approved.

## Who can use it

- Sign-in required. Roles that can open it: analyst, reviewer, quality, admin and auditor. Others receive 403.
- **New trend chart** shows to the quality role only. The server checks the role again on the form.

## Layout

- **Section tabs**: Charts (current), Evaluations, Flora and Product review. Product review shows only to quality, auditor and admin. In the sidebar the page sits under Trends, in the Work section.
- **Header**: title "Trend charts", an introduction ("A trend chart follows one test of one material at one stage: the reviewed results of its lots in the order their reviews were signed, judged by the limits and rules quality approved. A chart of stability results follows a test of a protocol's studies at one storage condition. A result that breaks a rule raises an out-of-trend alert for quality to evaluate.") and the **New trend chart** button.
- **Filter**: Search, Status, Stage.
- **Table** columns: Chart (TC-n link with the test name beneath, sortable), Material (code, sortable; the material name beneath for release results, or protocol, storage condition and container closure beneath for stability results), Test (test code, sortable), Stage, Version, Results, Last reviewed, State. Stage, Results and Last reviewed give way first on narrow screens. **Columns** chooses which columns show.
- **Empty states**: "No records yet" ("Quality creates a chart for each test whose results it wants to follow, from a numeric or count test of a specification in force, or from a stability study for its stability results.") with **New trend chart** for quality; "Nothing matches these filters" when a filter excludes everything.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New trend chart** | Quality role | Quality | Opens the New trend chart form |
| TC number | Each row | Any reader | Opens the chart |
| Version (v1, v2 ...) | The chart has a version in force | Any reader | Opens that limits or rules version |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, max 100 | No | Matches test code, test name, material code, material name, protocol code and storage condition (contains, any case) |
| Status | — | All, Open alerts, No approved version, Version drafted | No | Keeps charts with an open alert, with no approved version of limits or rules, or with a draft version |
| Stage | `Chart.stage` | All, Incoming material, In-process, Finished product, Stability | No | Keeps one stage |
| Chart | `Chart.pk`, `name` | TC-n | — | Identifier, with the test name beneath |
| Material | `Chart.material`, `protocol_code`, `condition`, `container_closure` | Code, with name or with protocol · condition · container closure beneath | — | The material followed; for stability results the material of the protocol's specification, with the studies and condition followed beneath |
| Test | `Chart.test_code` | Text | — | The test code of the specification line |
| Stage | `Chart.stage` | Label | — | Stage of the specification the chart was created from; Stability for charts of stability results |
| Version | `Limits.version` | v1, v2 ... | — | The approved version of limits (or rules) in force now; empty when none |
| Results | — | Count | — | Results plotted on the chart |
| Last reviewed | — | Date and time | — | When the review of the newest plotted result was signed |
| State | — | Status label | — | "N open alerts" (red), "No approved limits" or, for stability results, "No approved rules" (neutral), or "No open alert" (green) |

## Rules and hidden logic

- **State shown**: open alerts come first, then "No approved limits" ("No approved rules" for stability results) when no version is in force, otherwise "No open alert". An open alert is a result that conforms to its specification, broke a rule of the version in force when its review was signed, and is not covered by an evaluation.
- **Status filter**: Open alerts works out each chart's alerts from the record; No approved version keeps charts without any approved version; Version drafted keeps charts that have a draft.
- **Order and paging**: by material code then test code by default; sort by Chart, Material or Test. Paged on the server.
- **Filters**: held in the address, so a filtered list can be bookmarked. An unknown filter value gives no filter.
- **Permissions**: reading is open to the five roles above. Admin status alone gives no action.

## Related pages

- New trend chart; New trend chart of stability results (from a study's page)
- Chart record (each row)
- [Evaluations](/trends/evaluations/)
- [Reminders](/planning/reminders/), which lists open alerts too
- [Flora](/trends/flora/), the isolates found by organism
- [Product review](/trends/product-review/), for quality, auditor and admin
