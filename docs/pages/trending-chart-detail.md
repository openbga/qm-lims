---
title: Trend chart record
urls: trending:chart_detail
views: trending.views.chart_detail
templates: trending/chart_detail.html, ops/record.html
models: trending.Chart, trending.Limits, trending.Evaluation, trending.EvaluationAlert, analytical.AnalyticalTest, laboratory.GrowthPromotionCheck, laboratory.ReagentLot, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-20
summary: One trend chart, of release results, stability results or media performance: the drawing, the open alerts, the results, the limits or rules versions and the evaluations. Quality drafts limits or rules and evaluates alerts here.
---

## Common tasks

### Read the chart

1. Look at the drawing. Release results run in review order with the center line and limits. Stability results run over months on stability, a shape for each study, with the acceptance criterion.
2. Read [[Open alerts]] for results that broke a rule and that no evaluation covers yet; read [[Results]] for every plotted result, newest first.

### Draft the limits or rules

1. Select [[Draft limits]], or [[Draft rules]] on a chart of stability results. It shows to quality while the chart has no draft; with a draft it reads [[Open draft v1]] and opens that draft.
2. Another quality person approves the draft on its own page.

### Evaluate open alerts

1. Select [[Evaluate alerts]]. It shows to quality while the chart has an open alert.
2. Choose the alerts to look into together on the form that opens.

### Find out why a result is not drawn

1. Read [[Not plotted]]: it lists reviewed results of this test without a value in the chart's unit, with the reason.
2. On a chart of media performance it lists the results of growth-promotion checks set aside, with the reason they were set aside.

## Good to know

- A result that fails its specification is flagged "Out of specification" and raises no alert here; its out-of-specification investigation deals with it.
- Each result is judged by the version of limits or rules in force when its review was signed, so approving a new version does not re-judge earlier results.
- The drawing and the Results table show the latest 100 results; Results plotted counts all of them. Open alerts lists every open alert.
- A release chart leaves out stability and reassessment tests and counts a lot only while assigned to its material and stage. A stability chart plots only pull tests of its studies at its condition.
- Media performance runs in the order the media were read, judged by the version in force when each check was recorded. A result marked Failed its criterion raises no alert.

## Purpose

Shows one chart, of release results, stability results or media performance, with everything recorded about it, and leads to its limits or rules and its evaluations.

## Who can use it

- Sign-in required. Viewing: analyst, reviewer, quality, admin or auditor; others receive 403.
- **Draft limits** (**Draft rules** on a chart of stability results), **Open draft vN** and **Evaluate alerts** show to the quality role only; the server checks the role on each target page.

## Layout

- **Header**: the test name and material code ("Test name · MAT-CODE"; for stability results "Test name · protocol · storage condition"; for media performance "Quantity · organism strain · medium"), the state, TC-n and the action buttons.
- **Notice**: "Out-of-trend alerts" (red) with the number of results that broke a rule and are not covered by an evaluation; "No approved limits" (blue; "No approved rules" on a chart of stability results) when results are plotted but no alert is raised until a version is approved.
- **Details**, release results: Material, Stage, Test, Unit, Limits in force (v-number link or "None"); with limits in force also Center line, Limits (lower to upper) and Rules; then Results plotted and Created by.
- **Details**, media performance: Culture medium, Test organism (with the strain), Quantity, Unit (recovery only: %), Limits in force (v-number link or "None"); with limits in force also Center line, Limits and Rules; then Results plotted ("N from M lots") and Created by.
- **Details**, stability results: Product, Protocol (protocol code with the material beneath), Container and closure, Storage condition, Test, Unit, Rules in force (v-number link or "None"); with rules in force also Rules; then Results plotted ("N from M studies") and Created by.
- **Chart**, release results: the drawing with a key (Result, and, when they appear, Alert not evaluated, Alert evaluated, Out of specification, Center line, Limits, Specification limits) and a note when only the latest results are drawn.
- **Chart**, media performance: drawn as for release results, in the order the media were read and labelled with the day read. The key reads Failed its criterion and Check criteria in place of Out of specification and Specification limits. Hovering a mark shows its lot, the day read, the result and, when failed, "failed its check's criterion".
- **Chart**, stability results: the drawing over months on stability. Each study has its own marker shape, named in the key (with "and N more" when there are many), and its results are joined in time order. The key adds, when they appear, Alert, not evaluated; Alert, evaluated; Outside the acceptance criterion; and Acceptance criterion. Hovering a mark shows its study, result, time point and rules broken. Empty: "No result plotted yet" ("Results appear here once a review of this test is signed for a lot of this material and stage."; for stability results "Results appear here once a review of this test is signed for a pull of these studies at this condition."; for media performance "Results appear here once a growth-promotion check for release of a lot of this medium records this organism's result.").
- **Open alerts**, **Results**: columns Test (T-n link), Lot, Result, Review signed, Limits, Flag, Rules broken. Limits and Rules broken give way first on narrow screens. On a chart of stability results the columns are Test, Study (study link with the lot beneath), Time point (link to the pull), Result, Review signed, Rules (the version that judged it), Flag, Rules broken. Empty: "No open alert." and "No reviewed result of this test yet."
- **Open alerts**, **Results**, media performance: Lot (link to the culture medium lot, with its supplier lot beneath), Read on, Result, Found, Recorded, Limits, Flag, Rules broken. Recorded and Limits give way first on narrow screens, then Found and Rules broken. Empty: "No open alert." and "No result of a growth-promotion check for release in force yet." The notes say an open alert passed its check's criterion and broke a rule of the version in force when its check was recorded, and that a result that failed its check's criterion failed the check itself and raises no alert here.
- **Not plotted** (only when there is one): Test, Lot (Study and Time point on a chart of stability results), Review signed, Why. On a chart of media performance: Lot, Read on, Recorded, Why ("Set aside: <reason>"), with the note "Results of checks set aside because the test itself was not valid."
- **Limits versions**: Version, State, Basis, Center line, Lower limit, Upper limit, Approved. Empty: "No limits drafted yet."
- **Rules versions** (stability results, in place of Limits versions): Version, State, Rules, Approved. Empty: "No rules drafted yet."
- **Evaluations**: Evaluation (OOT-n link), State, Alerts, Opened. Empty: "No evaluation yet."
- **Signatures** and **History**: the signatures bound to the chart and the audit events of the chart.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Draft limits** / **Draft rules** | The chart has no draft (Draft rules on a chart of stability results) | Quality | Opens the draft form; it is the primary button while no alert is open |
| **Open draft vN** | The chart has a draft | Quality | Opens the draft limits version |
| **Evaluate alerts** | The chart has an open alert | Quality | Opens the Evaluate alerts form; it is the primary button |
| T-n, lot, study, time point, v-number, OOT-n links | In the tables | Any viewer | Open the test, the lot (a culture medium lot on a chart of media performance), the study, the pull, the version or the evaluation |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Material, Stage, Test, Unit | `Chart.material`, `stage`, `test_code`, `name`, `unit` | Text | — | What the chart follows, fixed when it was created |
| Culture medium, Test organism, Quantity | `Chart.medium`, `organism`, `strain`, `name` | Text | — | Media performance only: the medium's name its lots share, the test organism and strain, and Productivity ratio or Recovery of the expected count |
| Product, Protocol, Container and closure, Storage condition | `Chart.product`, `protocol_code`, `container_closure`, `condition` | Text | — | Stability charts only: the studies and condition the chart follows, fixed when it was created |
| Limits in force, Rules in force | `Limits.version` | v-number link | — | The approved version not yet superseded |
| Center line, Limits, Rules | `Limits.center`, `lower`, `upper`, `rules` | Figures in the chart's unit, rule texts | — | Of the version in force; Limits shows lower to upper with the one that exists |
| Results plotted | — | Count | — | Every plotted result; on a chart of media performance "N from M lots" |
| Created by | `Chart.created_by` | Person | — | Who created the chart |
| Result | `AnalyticalTest.reportable_value`, `reportable_display` | Number and unit | — | The result as reported, at its reporting precision; the exact value when no reported text exists |
| Review signed | — | Date and time | — | When the review signature was signed; results are ordered by it |
| Limits | `Limits.version` | v-number link | — | The version that judged the result; empty before any version was approved |
| Flag | — | "Out of specification" (red; "Failed its criterion" on a chart of media performance), "Alert, not evaluated" (red), or the OOT-n link with an "Alert" pill | — | Empty for a result that broke no rule |
| Read on, Found, Recorded | `GrowthPromotionCheck.read_on`, `results`, `recorded_at` | Date, text, date and time | — | Media performance: the day the media were read (results are ordered by it), what the result found in words (for example "Ratio 0.86: ...; minimum 0.7"), and when the check was recorded |
| Rules broken | `Limits.rules` | Text | — | The rules the result broke, with the run and trend lengths of its version; for stability results each rule with its figures, such as the prediction interval or the projected value |
| Study, Time point | `Pull.study`, `Pull.timepoint` | Links | — | Stability charts: the study (with its lot) and the time point of the pull the result belongs to |
| Results plotted | — | "N from M studies" | — | Stability charts: every plotted result and the studies they belong to |
| Why (Not plotted) | — | Text | — | "Not a numeric result", "In another unit (unit)" or "Reported as ..." |
| State | `Limits.state`, `superseded_at` | Draft, In force, Superseded | — | State of each limits version |

## Rules and hidden logic

- **Which results are plotted**: reviewed tests of lots whose current assignment is the chart's material and stage, with the chart's test code, a numeric or count result and a reportable value in the chart's unit, ordered by the time their review was signed. Tests of stability pulls and reassessments, invalidated, superseded and unfinished tests are not plotted.
- **Stability results plotted**: reviewed tests, with the chart's test code, of pulls of studies of the chart's protocol code and container closure, taken at the chart's storage condition, with a numeric or count value in the chart's unit, in review order. A study whose condition has no time-zero pull uses the time-zero pull of another condition: it is plotted and judges later results, but raises no alert on this chart (it is judged on the chart of its own condition). Time on stability is the time point's interval in months. Invalidated, superseded and unfinished tests are not plotted.
- **Stability rules**: only the rules of the version in force are judged, and a rule that lacks the data it needs raises no alert for that result. A result that fails its specification raises no alert but stays among the results later ones are judged with. The standard deviation behind an interval is at least the test's reporting step divided by √12, the scatter rounding alone gives. Figures are rounded to two decimals beyond the test's reporting precision before the result is compared.
- **Media performance plotted**: each result of the chart's organism and strain and quantity in the growth-promotion checks for release in force of culture medium lots named as the chart's medium (any case, surrounding spaces ignored). A check of a medium in use is not plotted or listed, and the database refuses an alert that names one. Productivity is the ratio as the check stored it; recovery is a counted result's mean as a whole percentage of its expected count. Results run in the order the media were read, the check recorded first coming first on the same day. A check set aside is listed under Not plotted. Each result is judged with the results before it by the limits version in force when its check was recorded. A result that failed its check's criterion (the minimum ratio of its procedure, or within a factor of 2 of the expected count, 50 to 200 %) is flagged "Failed its criterion", raises no alert and stays among the results later ones are judged with. A check recorded late for an earlier day, or set aside, changes the judgement of the results after it.
- **Judging**: each result is judged with the results before it by the limits version in force when its review was signed. A result before any approved version raises no alert. The rule is broken at the result that completes the pattern, and that result is flagged. Results are judged as the record stands: when an earlier result is invalidated or its lot is assigned again, the results after it are judged again, so an alert can appear or go. A result an evaluation covers keeps the version and rules recorded with its alert.
- **Alerts**: a result that conforms to its specification and breaks a rule raises an alert. A result that fails its specification is flagged "Out of specification" and raises none. Alerts are read from the record each time, not stored, until an evaluation covers them.
- **Paging**: the drawing and the Results table show the latest 100 results, with a note giving the count; Open alerts is not limited.
- **Header actions**: **Draft limits** is the primary button only while no alert is open; with open alerts **Evaluate alerts** is.
- **Signatures and history** are those of the chart object; limits and evaluation events are on their own pages.
- **Immutability**: a chart is never changed or deleted.

## Related pages

- [Trend charts](/trends/)
- Draft limits, Limits record
- Evaluate alerts, Evaluation record
- Test record and lot record (links in the tables); reagent lot record of a culture medium on a chart of media performance
- New trend chart of media performance
