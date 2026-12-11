---
title: Trend charts
urls: trending:chart_list
views: trending.views.chart_list
templates: ops/list.html
models: trending.Chart, trending.Limits, catalog.Material
reviewed: 2026-12-11
summary: Every trend chart, of release results, stability results or media performance, with the version in force and any open out-of-trend alerts. Find a chart or see which need attention.
---

## Common tasks

### Find a chart

1. Type a word of the test code, test name, material, protocol, storage condition, culture medium, organism or strain in [[Search]].
2. Narrow the list with [[Status]], [[Chart of]] or [[Stage]], then apply the filter.
3. Select the TC number to open the chart.

### See which charts need attention

1. Choose [[Open alerts]] in [[Status]] for charts with results that broke a rule and that no evaluation covers yet.
2. Choose [[No approved version]] for charts that raise no alert yet, or [[Version drafted]] for charts waiting for approval of a draft.
3. Quality: choose [[Awaiting my approval]] for the drafts you may approve yourself.

### Create a chart

1. Select [[New trend chart]]. It shows only to quality users.
2. Choose the test and enter a reason on the form that opens. A chart of stability results starts from a study page instead.
3. For a chart of media performance select [[New trend chart of media performance]] instead. It shows only to quality users.

## Good to know

- The state shows open alerts first: a chart with no approved version cannot raise an alert, so "No approved limits" or "No approved rules" means nothing is being judged yet.
- Alerts are worked out from the reviewed results each time the page opens; nothing is stored until quality evaluates them.
- The Results column counts every plotted result of the chart, not only the latest ones the chart page draws.
- On a chart of stability results the Material column shows the protocol, storage condition and container closure under the material code. Quality creates those charts from a study.
- A chart of media performance shows the medium with the organism and strain under Material, "Media performance" under Stage, and the day the media were read under Last reviewed.

## Purpose

The register of trend charts. A chart of release results follows one test of one material at one stage; a chart of stability results follows one test at one storage condition of a protocol's studies in one container closure; a chart of media performance follows one quantity of one test organism and strain on the lots of one culture medium. Each shows whether its results break the rules quality approved.

## Who can use it

- Sign-in required. Roles that can open it: analyst, reviewer, quality, admin and auditor. Others receive 403.
- **New trend chart** and **New trend chart of media performance** show to the quality role only. The server checks the role again on the form.

## Layout

- **Section tabs**: Charts (current), Evaluations, Flora and Product review. Product review shows only to quality, auditor and admin. In the sidebar the page sits under Trends, in the Work section.
- **Header**: title "Trend charts", an introduction ("A trend chart follows one test of one material at one stage: the reviewed results of its lots in the order their reviews were signed, judged by the limits and rules quality approved. A chart of stability results follows a test of a protocol's studies at one storage condition, and a chart of media performance the growth-promotion results of one test organism on a culture medium. A result that breaks a rule raises an out-of-trend alert for quality to evaluate."), the secondary **New trend chart of media performance** button and the **New trend chart** button.
- **Filter**: Search, Status, Chart of, Stage.
- **Table** columns: Chart (TC-n link with the test name beneath, sortable), Material (code, sortable; the material name beneath for release results, or protocol, storage condition and container closure beneath for stability results; for media performance the culture medium with the organism and strain beneath), Test (test code, sortable), Stage ("Media performance" for a chart of media performance), Version, Results, Last reviewed, State. Stage, Results and Last reviewed give way first on narrow screens. **Columns** chooses which columns show.
- **Empty states**: "No records yet" ("Quality creates a chart for each test whose results it wants to follow, from a numeric or count test of a specification in force, from a stability study for its stability results, or from the growth-promotion results of a culture medium.") with **New trend chart** for quality; "Nothing matches these filters" when a filter excludes everything.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New trend chart** | Quality role | Quality | Opens the New trend chart form |
| **New trend chart of media performance** | Quality role | Quality | Opens the New trend chart of media performance form |
| TC number | Each row | Any reader | Opens the chart |
| Version (v1, v2 ...) | The chart has a version in force | Any reader | Opens that limits or rules version |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, max 100 | No | Matches test code, test name, material code, material name, protocol code, storage condition, culture medium, organism and strain (contains, any case) |
| Status | — | All, Open alerts, No approved version, Version drafted, Awaiting my approval | No | Keeps charts with an open alert, with no approved version of limits or rules, with a draft version, or with a draft version you may approve |
| Chart of | `Chart.kind` | All, Release results, Stability results, Media performance | No | Keeps one kind of chart |
| Stage | `Chart.stage` | All, Incoming material, In-process, Finished product, Stability | No | Keeps one stage; a chart of media performance has none, so choosing a stage leaves it out |
| Chart | `Chart.pk`, `name` | TC-n | — | Identifier, with the test name beneath |
| Material | `Chart.material`, `protocol_code`, `condition`, `container_closure`, `medium`, `organism`, `strain` | Code, with name or with protocol · condition · container closure beneath; or the medium with organism and strain beneath | — | The material followed; for stability results the material of the protocol's specification, with the studies and condition followed beneath; for media performance the culture medium and test organism |
| Test | `Chart.test_code` | Text | — | The test code of the specification line |
| Stage | `Chart.stage`, `kind` | Label | — | Stage of the specification the chart was created from; Stability for charts of stability results; "Media performance" for charts of media performance |
| Version | `Limits.version` | v1, v2 ... | — | The approved version of limits (or rules) in force now; empty when none |
| Results | — | Count | — | Results plotted on the chart |
| Last reviewed | — | Date and time, or date | — | When the review of the newest plotted result was signed; on a chart of media performance the day the media of the newest plotted result were read |
| State | — | Status label | — | "N open alerts" (red), "No approved limits" or, for stability results, "No approved rules" (neutral), or "No open alert" (green) |

## Rules and hidden logic

- **State shown**: open alerts come first, then "No approved limits" ("No approved rules" for stability results) when no version is in force, otherwise "No open alert". An open alert is a result that conforms to its specification, broke a rule of the version in force when its review was signed, and is not covered by an evaluation; on a chart of media performance, a result that passed its check's criterion and broke a rule of the version in force when its check was recorded.
- **Status filter**: Open alerts works out each chart's alerts from the record; No approved version keeps charts without any approved version; Version drafted keeps charts that have a draft.
- **Awaiting my approval**: keeps the charts with a draft version that you may approve: you hold the quality role on an active account, and you neither drafted the version nor changed it. Holding other roles too does not lift this. Other roles, and inactive accounts, get an empty list. Refusals that apply to every approver are not applied here: a computed draft whose baseline results changed, or a draft whose settings cannot be approved, still shows, and its approval page says why. The quality dashboard counts the same rows, and its count of charts with open alerts is the rows of Open alerts.
- **Order and paging**: by material code, then culture medium, then test code by default; sort by Chart, Material or Test. Paged on the server.
- **Filters**: held in the address, so a filtered list can be bookmarked. An unknown filter value gives no filter.
- **Permissions**: reading is open to the five roles above. Admin status alone gives no action.

## Related pages

- New trend chart; New trend chart of stability results (from a study's page); New trend chart of media performance
- Chart record (each row)
- [Evaluations](/trends/evaluations/)
- [Reminders](/planning/reminders/), which lists open alerts too
- [Flora](/trends/flora/), the isolates found by organism
- [Product review](/trends/product-review/), for quality, auditor and admin
