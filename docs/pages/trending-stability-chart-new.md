---
title: New trend chart of stability results
urls: trending:stability_chart_new
views: trending.views.stability_chart_new
templates: catalog/form.html
models: trending.Chart, stability.Study, stability.Protocol, catalog.Material, core.AuditEvent
reviewed: 2026-11-30
summary: Create a trend chart that follows one numeric or count test at one storage condition for the studies of a protocol in one container closure. Opened from a stability study. Quality only.
---

## Common tasks

### Create a chart of stability results

1. On the study page, select [[Trend chart]] under More.
2. Choose the [[Storage condition]] and the [[Test]], and enter the [[Reason]].
3. Select [[Create chart]]. The chart opens; draft its rules next.

### Go on to the rules

1. After the chart opens, select [[Draft rules]] to choose the rules that judge its results.

### Leave without creating

1. Select [[Cancel]]. You return to the study.

## Good to know

- One chart follows every study of the protocol in this container closure, including studies started later, not only the study you came from.
- Only numeric and count tests that the protocol's specification in force states are offered, with or without limits.
- Results are plotted at once, but no alert is raised until another quality person approves a version of the rules.
- A chart is never changed or deleted. There is one chart for each protocol, container closure, condition and test.

## Purpose

Starts the trend chart of one test at one storage condition for the studies of one protocol in one container closure, from a stability study.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403. The role is checked before anything else.
- The study must belong to a protocol that names a specification; otherwise the page gives 404.

## Layout

- **Header**: title "New trend chart of stability results" and an introduction: what a chart of stability results is, then "The chart follows every study of <protocol> (<product>) in <container closure>, those started later included." When the protocol's specification states no numeric or count test for the tests it names, the introduction adds that no chart can be created.
- **Record** panel: Study, Protocol, Container and closure.
- **Form sections**: Chart (Storage condition, Test), Change control (Reason). Buttons **Cancel** (to the study) and **Create chart**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Create chart** | Always | Quality | Creates the chart; message "TC-n created. Draft its rules next."; opens the chart |
| **Cancel** | Always | Quality | Returns to the study |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Storage condition | `Chart.condition` | Choice of the protocol's conditions | Yes | The condition whose results the chart follows. A study's time-zero result counts at every condition that has none of its own |
| Test | `Chart.test_code` (copied with `name`, `unit`, `decimals`) | Choice, shown as test code · name (unit) | Yes | A numeric or count test of the protocol, as the version in force of its specification states it now. The chart follows it in that unit |
| Reason | audit reason | Text, max 2000 | Yes | Stored in the audit event |

## Rules and hidden logic

- **Tests offered**: the numeric and count lines that the specification version in force states for the tests the protocol's time points name.
- **Checked again on saving**: "Choose a study whose protocol names a specification."; "Choose a storage condition of the protocol."; "Choose a numeric or count test of the protocol that its specification in force states."; "This test at this condition has a chart for the studies of <protocol> in this container closure."; "A reason is required."
- **What the chart takes**: the material of the protocol's specification, stage Stability, the protocol code and product, the study's container closure, the condition, and the test code, name, unit and reporting decimals of the line. Charts of one material are created one at a time, so two requests cannot create the same chart.
- **Audit**: event `trend_chart.created` with the chart snapshot, the study and protocol identifiers and your reason.
- **Immutability**: the database refuses deleting or changing a chart.
- Not enforced by this page: which tests deserve a chart.

## Related pages

- Study record (where you come from)
- [Trend charts](/trends/)
- Chart record (opens after saving)
