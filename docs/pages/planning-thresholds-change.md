---
title: Change thresholds
urls: planning:thresholds_change
views: planning.views.thresholds_change
templates: planning/thresholds_change.html
models: planning.Threshold
reviewed: 2026-12-11
summary: Set after how many calendar days an item waiting for a signature counts as waiting too long on the dashboards, for each kind of queue, with a reason. Quality only; a threshold applies at once.
---

## Common tasks

### Set or change a threshold

1. Enter the days for [[Review]], [[Quality assessment]], [[Investigation]] or [[Impact assessment]].
2. Enter the [[Reason]] and select [[Change thresholds]].

### Remove a threshold

1. Clear the days of that kind of queue, give the reason and select [[Change thresholds]].

## Good to know

- A threshold applies at once to everything waiting. Dashboards read the one in force when they are opened.
- Without a threshold nothing counts as waiting too long; only the oldest age is shown. There is no default. Review is read by the reviewer dashboard, the other three by the quality dashboard.
- Only the kinds whose days change get a new record; leaving all as they are is refused.
- If someone changed the thresholds after you opened the page, nothing is saved. Open it again.

## Purpose

Changes the attention thresholds: the calendar days an item may wait for a signature before the dashboards count it as waiting too long.

## Who can use it

- Sign-in required, with the role **quality**. Other roles, including admin, receive 403.

## Layout

- Breadcrumbs: Planning / Targets and thresholds / Change thresholds. Title and the introduction "Calendar days an item may wait for a signature before the dashboards count it as waiting too long. A new threshold applies at once to everything waiting."
- The form: Review, Quality assessment, Investigation and Impact assessment (each in days, filled with the threshold in force, help "Leave blank for no threshold."), Reason, then **Cancel** and **Change thresholds**. A note says the change is recorded in the audit trail with your reason.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Change thresholds** | Always | Quality | Records each changed threshold and returns to Targets and thresholds with "The attention thresholds are changed." |
| **Cancel** | Always | Quality | Returns to Targets and thresholds without changes |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Review / Quality assessment / Investigation / Impact assessment | `Threshold.days` | Whole days, 1 to 365 | No | Days an item waiting in that kind of queue may wait before it counts as waiting too long. Blank: no threshold |
| Reason | `Threshold.reason` | Text, up to 2000 characters | Yes | Why the thresholds change, for example the procedure that sets them |
| (hidden) expected | — | — | — | The thresholds the page showed, to refuse a change made meanwhile |

## Rules and hidden logic

- Each kind whose days differ from the threshold in force gets a new row and the audit event `attention_threshold.set` with the days before and after and the reason. Unchanged kinds add nothing; if none changed: "Nothing changed: every threshold is already as entered."
- Rows are append-only: the newest row of a kind is the threshold in force. Changes are serialized; when they changed after the page was opened: "The attention thresholds changed after this page was opened. Open it again to see the thresholds in force."
- Days outside 1 to 365 are refused on the form and by the database. A blank reason is refused.
- Which dashboard reads which kind: Review is read by the [Reviewer dashboard](/dashboard/reviewer/). On the [Quality dashboard](/dashboard/quality/), Quality assessment is read for sampling deviations, sample receipts and storage excursions; Investigation for out-of-specification investigations, monitoring investigations and out-of-trend evaluations; Impact assessment for open impact assessments. Each shows "N waiting over X days"; for a kind with no threshold the dashboard shows only ages.

## Related pages

- [Targets and thresholds](/planning/targets/)
- [Reviewer dashboard](/dashboard/reviewer/): where the Review threshold counts items as waiting too long.
- [Quality dashboard](/dashboard/quality/): where the Quality assessment, Investigation and Impact assessment thresholds do.
