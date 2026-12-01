---
title: Set trend rules
urls: monitoring:limits_trend
views: monitoring.views.limits_trend
templates: catalog/form.html
models: monitoring.Limits, monitoring.Point, core.AuditEvent
reviewed: 2026-12-01
summary: Choose the trend rules of a draft limits version of a monitoring point and their numbers. Quality only. Whoever sets them cannot approve the draft. They apply to samples taken once the version is approved.
---

## Common tasks

### Set the trend rules

1. Tick each rule in [[Trend rules]] that the monitoring procedure calls for.
2. Fill in the numbers of every rule ticked.
3. Enter the [[Reason for change]] and select [[Save trend rules]]. You return to the limits record.

### Take all trend rules away

1. Untick every rule, enter the reason and select [[Save trend rules]].

### Leave the rules as they are

1. Select [[Cancel]]. Nothing changes.

## Good to know

- Each rule is judged for each parameter separately, and for samples at rest and in operation separately, in the order the samples were taken.
- A rule you do not tick keeps no numbers. Choosing no rule judges each reading only against its alert level and action limit.
- The rules apply to samples taken once another quality person approves the version. A new draft starts with the rules of the version its parameters come from.
- Setting the rules makes you one of the draft's authors: you cannot approve it afterwards.
- An approved version cannot be changed. The page sends you back to it and says to draft a new version.

## Purpose

Sets the trend rules of a draft limits version: the patterns of results that raise a trend alert for quality to investigate.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- An approved version returns to its limits record with "CODE vN is approved: draft a new version instead."

## Layout

- **Header**: title "Set trend rules · CODE vN" and an introduction that asks you to choose the patterns the laboratory's monitoring procedure defines and to fill in the numbers of each rule chosen, repeats how each rule is judged, and says the rules apply once another quality person approves the version.
- **Record** panel: Point, Kind.
- **Form sections**: Trend rules (the four checkboxes); one section for each rule with its numbers: Excursions in a row, Excursions within a number of days, Action-limit excursions within a number of days, Results in a row each nearer the limit; and Change control (Reason for change). A hidden expected revision. Buttons **Cancel** (to the limits record) and **Save trend rules**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Save trend rules** | Draft | Quality | Saves; message "Trend rules of CODE vN saved."; returns to the limits record |
| **Cancel** | Always | Quality | Returns to the limits record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Trend rules | `Limits.trend_rules` | Checkboxes: Excursions in a row; Excursions within a number of days; Action-limit excursions within a number of days; Results in a row each nearer the limit | No | The patterns that raise a trend alert. None chosen: no trend rule |
| Samples in a row | `row_count` | Whole number, 2 to 10 | With "Excursions in a row" | Samples in a row with an excursion of the parameter |
| Excursions | `frequent_count` | Whole number, 2 to 20 | With "Excursions within a number of days" | Excursions of the parameter, at either level, within the days below |
| Within days | `frequent_days` | Whole number, 1 to 366 | With the same rule | The day of the latest sample and the days before it |
| Action-limit excursions | `action_count` | Whole number, 2 to 10 | With "Action-limit excursions within a number of days" | Excursions beyond the action limit within the days below |
| Within days | `action_days` | Whole number, 1 to 366 | With the same rule | The day of the latest sample and the days before it |
| Results in a row | `drift_count` | Whole number, 5 to 10 | With "Results in a row each nearer the limit" | Results in a row each nearer the limit than the one before |
| Reason for change | audit reason | Text, max 2000 | Yes | Stored in the audit event |
| Expected revision (hidden) | `Limits.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **What the rules find**: a reading raises a trend alert when it completes the pattern. Excursions in a row: it and the samples before it, all excursions. Excursions within a number of days: it is an excursion and the count is reached on its day and the days before. Action-limit excursions: the same, for readings beyond the action limit. Results in a row each nearer the limit: higher for a "not more than" limit, lower for a "not less than" one, whether or not any is an excursion; a reading reported as less or more than a value, or in another unit, breaks the run.
- **Who judges**: each reading is judged by the trend rules of its own sample's limits version, together with the readings before it.
- **Validations**: "Needed for the rule “<rule>”." when a rule is ticked and a number is empty; "Enter a whole number from X to Y." for a number out of range; "Nothing was changed." when the rules and numbers equal the stored ones; "A reason is required."
- **Checks on saving** (under the point's lock): still a draft; the revision is unchanged ("Record changed. Reload before saving.").
- **Effect**: the rules are stored, numbers of rules not ticked are cleared, the revision rises by 1 and audit event `monitoring_limits.trend_rules_set` records the before and after with your reason. The database also refuses a rule without its numbers in range.
- **Independence**: this event makes you an author of the draft, so you cannot approve it.

## Related pages

- Limits record
- Change draft, Approve limits
- [Trend alerts](/monitoring/trend-alerts/)
