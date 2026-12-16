---
title: New check version
urls: laboratory:check_plan_new
views: laboratory.check_views.check_plan_new
templates: ops/check_plan.html, ops/_check_point.html
models: laboratory.Equipment, laboratory.InstrumentCheckPlan
reviewed: 2026-12-15
summary: Draft the checks an instrument needs between calibrations. Set the interval, the limits for each reference and whether a missing check blocks use.
---

## Common tasks

### Set the interval and rule for use

1. Check the asset number and description.
2. Enter [[Interval in days]]. Enter 1 for each day of use.
3. Tick [[Block use when the check is missing]] if the instrument needs a passing check before use.
4. Give the [[Reason]] for this version.

### Set the limits

1. Enter the [[Reference]], [[Expected value]], [[Tolerance]] and [[Unit]] for the first point.
2. Fill in the next point if needed. For more rows, select [[Add a point]].
3. Select [[Save draft]]. A different quality person can now approve it on the equipment record.

## Good to know

- Only the newest draft can be approved. The previous approved version stays in force until then.
- Leave unused extra rows completely blank.
- A reading exactly at the tolerance limit passes. Any reading outside tolerance takes the instrument out of service, even when a missing check would allow use.

## Purpose

Set the requirements for one instrument's checks between calibrations.

## Who can use it

Signed-in quality staff only. Other roles receive 403. An administrator needs the quality role too.

## Layout

The form shows the asset ID and description above the interval, missing-check setting and reason. Two point rows follow, with room for more.

## Actions

- **Add a point** adds a row when JavaScript is available, up to 20 points.
- **Save draft** creates the next version, returns to the equipment record and names the version awaiting independent approval.
- **Cancel** returns without saving.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Interval in days | `InstrumentCheckPlan.interval_days` | Whole days, 1 to 32767 | Yes | Defaults to 1. The next check falls due this many calendar days after a passing check. |
| Block use when the check is missing | `blocks_use` | Checkbox | No | Initially clear. If ticked, a missing check prevents use. |
| Reason | `AuditEvent.reason` | Text, up to 2000 characters | Yes | Why this version is needed |
| Reference | `points` | Text, up to 200 characters | Each point | Weight, buffer or standard to check against |
| Expected value / Tolerance | `points` | Decimal, up to 12 whole and 8 fractional digits | Each point | Target and maximum absolute difference. Tolerance must be zero or greater. |
| Unit | `points` | Choice | Each point | One unit for both values and the reading |
| Expected version (hidden) | — | Whole number | Yes | Latest draft or approved version when the page opened, or 0 for the first |
| Point counts (hidden) | — | Whole numbers | Yes | Number of rows shown and initial rows |

## Rules and hidden logic

- At least one complete point is required. Partial rows, invalid limits and a newer version saved while you worked are refused. Reload if the version changed.
- Each save creates a separate version and an attributed `instrument_check.drafted` event. It takes no PIN. The draft cannot change an existing approval or authorize use.

## Related pages

- Equipment record and Approve check version
- [Equipment](/laboratory/equipment/)
