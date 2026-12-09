---
title: New trend chart of media performance
urls: trending:media_chart_new
views: trending.views.media_chart_new
templates: catalog/form.html
models: trending.Chart, laboratory.GrowthPromotionCheck, laboratory.ReagentLot, core.AuditEvent
reviewed: 2026-12-09
summary: Create a trend chart that follows one test organism and strain on the lots of one culture medium: the productivity ratio, or the recovery of a counted check, of its growth-promotion checks for release. Quality only.
---

## Common tasks

### Create a chart of media performance

1. Select [[New trend chart of media performance]] on the trend chart list, or [[Trend chart of media performance]] under [[More]] on a culture medium lot.
2. Choose the [[Medium, organism and quantity]] and enter the [[Reason]].
3. Select [[Create chart]]. The chart opens; draft its limits next.

### Go on to the limits

1. After the chart opens, select [[Draft limits]]. Computed limits need at least 10 results of checks read in the baseline period.

### Leave without creating

1. Select [[Cancel]]. You return to the trend chart list.

## Good to know

- Only what a check for release in force holds a result of, and no chart follows yet, is offered; checks of a medium in use are never charted. When nothing is left, no chart can be created.
- The chart follows every lot with the medium's name, whatever the case or surrounding spaces, lots received later included, not only the lot you came from.
- Productivity is the ratio against the reference medium. Recovery is a counted check's mean count as a whole percentage of its expected count.
- Results are plotted at once, but no alert is raised until another quality person approves a version of the limits.
- A chart is never changed or deleted. There is one chart for each medium, test organism, strain and quantity.

## Purpose

Starts the trend chart of one quantity (productivity ratio or recovery) of one test organism and strain on the lots of one culture medium, from the results of growth-promotion checks for release in force.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403. The role is checked before anything else.
- Reached from the Trend charts list (**New trend chart of media performance**) and from a culture medium lot with a growth-promotion check (**Trend chart of media performance** under More). Both show to quality only.

## Layout

- **Header**: breadcrumbs (Trends, New trend chart of media performance), title "New trend chart of media performance" and an introduction: "A trend chart of media performance follows one test organism and strain on the lots of one culture medium: the productivity ratio, or the recovery of a counted check, of each growth-promotion check for release in force, in the order the media were read, judged by the limits and rules quality approved. The chart follows every lot of the medium, those received later included. Results are plotted at once; alerts start when limits are approved." When nothing can be charted it adds "No growth-promotion check for release in force holds a productivity ratio or a counted result that no chart follows yet, so no chart can be created."
- **Form sections**: Chart (Medium, organism and quantity), Change control (Reason). Buttons **Cancel** (to the trend chart list) and **Create chart**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Create chart** | Always | Quality | Creates the chart; message "TC-n created. Draft its limits next."; opens the chart |
| **Cancel** | Always | Quality | Returns to the trend chart list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Medium, organism and quantity | `Chart.medium`, `organism`, `strain`, `test_code` (copied with `name`, `unit`, `decimals`) | Choice, shown as medium · organism strain · quantity · N results, last read YYYY-MM-DD | Yes | The culture medium (its lots of the same name), the test organism and strain, and the productivity ratio against the reference medium or the recovery of a counted check |
| Reason | audit reason | Text, max 2000 | Yes | Stored in the audit event |

## Rules and hidden logic

- **Choices offered**: the results of growth-promotion checks for release in force (recorded, not set aside) of culture medium lots that are a "Productivity ratio against the reference medium" or a "Growth on a solid medium, counted" result, grouped by lot name, organism and strain (compared without regard to case or surrounding spaces) and quantity, leaving out those a chart follows. A check of the medium in use is never offered, even named directly. Ordered by medium. The count and the last day read are of those checks; the latest result stands for the choice.
- **What the chart takes**: the medium name of the lot of that result, the organism and strain as recorded (surrounding spaces removed), and the quantity: test code `productivity` ("Productivity ratio", no unit, 2 decimals) or `recovery` ("Recovery of the expected count", %, 0 decimals). The chart has no material and no stage.
- **Checked again on saving**: the choices are read again, so a choice that a chart now follows, or whose latest check changed, is refused by the form. Then, under a lock that lets one chart of media performance be created at a time: "Choose a medium, organism and quantity that a growth-promotion check in force holds a result of."; "<quantity> of <organism> <strain> on <medium> has a chart."; "A reason is required."
- **Audit**: event `trend_chart.created` with the chart snapshot, the check, lot identifier and place of the result chosen, and your reason.
- **Immutability**: the database refuses deleting or changing a chart, and a second chart of the same medium, organism, strain and quantity (any case).
- Not enforced by this page: which media and organisms deserve a chart.

## Related pages

- [Trend charts](/trends/) (Cancel returns here)
- Reagent lot record of a culture medium (Trend chart of media performance, under More)
- Chart record (opens after saving)
