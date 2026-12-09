---
title: Draft limits
urls: trending:limits_new
views: trending.views.limits_new
templates: catalog/form.html
models: trending.Chart, trending.Limits, core.AuditEvent
reviewed: 2026-12-09
summary: Draft the next version of a chart's limits and rules, or for a chart of stability results its rules and their settings. Quality only. Another quality person approves the draft.
---

## Common tasks

### Compute limits from a baseline

1. Under [[Limits]] choose [[Computed from a baseline of results]], then enter [[Baseline from]] and [[Baseline to]].
2. Tick the [[Rules]] to apply and state the [[Basis of the limits]].
3. Enter the [[Reason for change]] and select [[Save draft]].

### Choose the rules of a stability chart

1. Tick the [[Rules]] to apply and set [[Confidence of the prediction intervals]], [[Earlier time points needed]] and [[Other studies needed]].
2. For the change rule enter [[Change from the initial result]]; for the projection rule enter [[Shelf life (months)]].
3. State the [[Basis of the rules]], enter the [[Reason for change]] and select [[Save draft]].

### Enter the limits yourself

1. Under [[Limits]] choose [[Entered]].
2. Enter [[Lower limit]], [[Upper limit]] or both. Add [[Center line]] and [[Standard deviation (σ)]] when the rules you tick need them.
3. State the [[Basis of the limits]], enter the [[Reason for change]] and select [[Save draft]].

## Good to know

- Computed limits need at least 8 results in the baseline (10 on a chart of media performance); 20 or more are advised, and the draft says so when it has fewer.
- Results that fail their specification, or on a chart of media performance their check's criterion, are left out of the baseline, so they do not widen the limits.
- A chart has one draft at a time. With a draft, this page sends you to it.
- Whoever drafts or changes a draft cannot approve it.
- On a chart of stability results the page asks for rules and settings, not limits: nothing is computed, and a setting of a rule you did not tick is dropped.

## Purpose

Creates the next version of a chart's limits (or, for stability results, its rules and their settings) as a draft.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.

## Layout

- **Header**: title "Draft limits · TC-n" ("Draft rules · TC-n" for stability results) and an introduction: "Computed limits are worked out when you save, from the results reviewed in the baseline period, leaving out results that failed their specification; at least 8 are needed and 20 or more are advised. Another quality person approves the draft with a signature, and results reviewed from then on are judged by it."
- **Record** panel: Chart and Unit (on a chart of media performance, Unit only for recovery).
- **Introduction** on a chart of media performance: "Computed limits are worked out when you save, from the results of the checks read in the baseline period, leaving out results that failed their check's criterion; at least 10 are needed and 20 or more are advised. Another quality person approves the draft with a signature, and the results of checks recorded from then on are judged by it." Its form sections are those of release results.
- **Form sections** for a chart of stability results: Rules (Rules, Confidence of the prediction intervals, Earlier time points needed, Other studies needed), Change and projection (Change from the initial result, The change is a percentage of the initial result, Shelf life (months)), Basis (Basis of the rules), Change control (Reason for change). The introduction reads: "Each result is judged with the results reviewed before it. The prediction intervals are two-sided, for one new result: from the least-squares line of the study's results at earlier time points, or from the other studies at the same time point, each counted once by the mean of its results there. Their bounds, a change and a projection are rounded to two decimals beyond the test's reporting precision before the result is compared. Another quality person approves the draft with a signature, and results reviewed from then on are judged by it."
- **Form sections** for release results: Limits (Limits, Baseline from, Baseline to, Center line, Standard deviation (σ), Lower limit, Upper limit), Rules (Rules, Results in a run, Results in a trend), Basis (Basis of the limits), Change control (Reason for change). Buttons **Cancel** (to the chart) and **Save draft**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Save draft** | Always | Quality | Creates the draft; message "Limits vN drafted." ("Rules vN drafted." for stability results); opens the version |
| **Cancel** | Always | Quality | Returns to the chart |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Limits | `Limits.basis` | Computed from a baseline of results, Entered | Yes | Computed: center line is the mean of the baseline results and the limits are 3σ either side, σ from the average moving range divided by 1.128. Entered: your own alert limits |
| Baseline from | `baseline_from` | Date | Computed only | First day of the baseline: results whose review was signed from this day (on a chart of media performance, results of checks read from this day) |
| Baseline to | `baseline_to` | Date | Computed only | Last day of the baseline, not after today |
| Center line | `center` | Decimal, chart's unit | No (entered) | Needed by the run, 2 of 3 and 4 of 5 rules |
| Standard deviation (σ) | `sigma` | Decimal above 0 | No (entered) | Needed by the 2 of 3 and 4 of 5 rules |
| Lower limit | `lower` | Decimal | Entered: lower, upper or both | Alert limit below |
| Upper limit | `upper` | Decimal | Entered: lower, upper or both | Alert limit above; must be above the lower limit |
| Rules | `rules` | Checkboxes | No | A result outside the limits is always applied. Others: results in a row on the same side of the center line; results in a row each higher or each lower; 2 of 3 results in a row more than 2σ from the center line; 4 of 5 more than 1σ |
| Results in a run | `run_length` | Whole number 6 to 12, default 8 | Yes | For the run rule |
| Results in a trend | `trend_length` | Whole number 5 to 10, default 6 | Yes | For the trend rule |
| Basis of the limits | `rationale` | Text | Yes | Why these limits and rules: the data, the process knowledge or the procedure they come from |
| Rules (stability) | `rules` | Checkboxes, at least one | Yes | Prediction: a result outside the prediction interval of the study's results at earlier time points. Time point: outside the prediction interval of the other studies at its time point. Change: a change from the study's time-zero mean of at least the amount set. Projection: the study's line outside the acceptance criterion at the shelf life |
| Confidence of the prediction intervals | `confidence` | 95 % or 99 %, default 99 % | Yes | Used by the prediction and time-point rules |
| Earlier time points needed | `min_times` | Whole number 3 to 8, default 4 | Yes | The study's earlier time points with a result needed before the prediction rule judges a result |
| Other studies needed | `min_studies` | Whole number 3 to 10, default 3 | Yes | The other studies with a result at the time point needed before the time-point rule judges a result |
| Change from the initial result | `change_amount` | Decimal above 0, in the chart's unit or in % | With the change rule | The change, either way, from the mean of the study's time-zero results that raises an alert |
| The change is a percentage of the initial result | `change_percent` | Checkbox | No | Reads the amount as a percentage of the initial result |
| Shelf life (months) | `shelf_life_months` | Whole number 1 to 120 | With the projection rule | Where the study's line is compared with the acceptance criterion |
| Basis of the rules | `rationale` | Text | Yes | Why these rules and settings |
| Reason for change | audit reason | Text, max 2000 | Yes | Stored in the audit event |

## Rules and hidden logic

- **One draft**: with a draft, opening this page gives "TC-n has a draft version: change that draft." and goes to the draft; saving checks it again under lock.
- **Computed figures**: the baseline is the plotted results whose review was signed on the local days from Baseline from to Baseline to and before the moment the draft is saved (a result reviewed later the same day is not part of it), in review order, without results that fail their specification. Center line and σ are rounded half up to the test's reporting decimals plus 2 (6 places when the test reports exact values); the limits are center ± 3σ from those rounded figures. The baseline results are stored with the draft.
- **Computed figures, media performance**: the baseline is the plotted results of checks read on the days from Baseline from to Baseline to and recorded before the moment the draft is saved, in the order the media were read, without results that failed their check's criterion. At least 10 are needed. Figures are rounded to the chart's decimals plus 2 (4 places for the productivity ratio, 2 for recovery). Each baseline result is stored with its check, place, lot, value, day read and recording time.
- **Baseline refusals**: "State the first day of the baseline."; "State the last day of the baseline."; "The baseline cannot end after today."; "The baseline cannot end before it starts."; fewer than 8 results, 10 on a chart of media performance ("The baseline holds N results; computed limits need at least 8. Choose a longer period or enter the limits.", with 10 on a chart of media performance); results that do not vary ("The baseline results do not vary, so no limits can be computed from them. Enter the limits instead.").
- **Entered refusals**: "Enter a lower limit, an upper limit or both."; "The upper limit must be above the lower limit."; "σ must be above zero."; "The center line must lie between the limits." With Entered limits, baseline dates are discarded; with Computed limits, the figures are worked out and replace any typed.
- **Rule refusals**: "A result outside the limits is always a rule."; "The rules chosen need a center line."; "The 2 of 3 and 4 of 5 rules need σ."; "State the basis of these limits."; "Choose between 6 and 12." and "Choose between 5 and 10."; "A reason is required."
- **Stability rules**: the change amount and the shelf life of a rule that is not ticked are stored empty; the confidence and the two minimums are always kept, and shown only with the rules that use them. The standard deviation behind an interval is at least the test's reporting step divided by √12. Refusals: "Choose at least one rule."; "Choose 95 or 99 %."; "Choose between 3 and 8." and "Choose between 3 and 10."; "The change rule needs an amount above zero."; "The projection rule needs a shelf life of 1 to 120 months."; "State the basis of these rules."; "A reason is required." Approval checks the settings again.
- **Version**: the next number after the highest version of the chart; revision 1; drafted by you.
- **Audit**: event `trend_limits.drafted` with the snapshot and your reason.
- Not enforced by this page: that the baseline results of a chart of media performance come from different lots (a lot checked twice counts twice); which rules, confidence or shelf life suit the test; each further rule finds smaller shifts and also raises more alerts on chance variation.

## Related pages

- Chart record
- Limits record (opens after saving)
- Change draft, Approve limits
