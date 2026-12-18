---
title: Targets and thresholds
urls: planning:targets
views: planning.views.targets
templates: planning/targets.html
models: planning.Target, planning.Threshold
reviewed: 2026-12-16
summary: How many calendar days a test of each kind of work is due after it is assigned, and after how many days a waiting item counts as waiting too long, with every change of both. Quality changes them.
---

## Common tasks

### See the targets in force

1. Read [[Targets in force]]: lot testing, stability testing, reassessment testing and cleaning verification testing.

### See the attention thresholds in force

1. Read [[Attention thresholds in force]]: one per kind of queue, or "No threshold".

### Change a target or a threshold

1. Select [[Change targets]] or [[Change thresholds]] (quality only), enter the days and your reason, and save.

## Good to know

- A test keeps the target in force when it was assigned. A new target applies to tests assigned after it is set.
- A planner's date on a test wins over the target. Without a target, a test has no due date until someone plans one.
- A threshold applies at once to everything waiting. Without one, a dashboard shows only the oldest age for that queue and counts nothing as waiting too long.
- Every change is kept: Target changes and Threshold changes show who set each, when and why. Each pages on its own.

## Purpose

Shows the laboratory's turnaround targets, the number of calendar days after assignment by which a test is due, for each kind of work, and the attention thresholds, the calendar days after which an item waiting for a signature counts as waiting too long on the dashboards, with the history of their changes.

## Who can use it

- Sign-in required. The roles **analyst**, **reviewer**, **quality**, **admin** and **auditor** can open it; other accounts receive 403.
- **Change targets** and **Change thresholds** are shown to **quality** only.

## Layout

- **Section tabs** (Work list, Workload, Reminders, Figures, Reviewed tests and Lots and investigations (for reviewers, quality, auditors and administrators), Targets and thresholds), title, the introduction and, for quality, **Change targets** and **Change thresholds**.
- **Targets in force**: Work (Lot testing, Stability testing, Reassessment testing, Cleaning verification testing), Target ("N days" or "No target"), Since, Set by.
- **Target changes**: every target set, newest first: Set, Work, Target, Set by, Reason. **Columns** chooses which columns show and their order, saved for your account. Footer: "Showing X–Y of N changes"; **Rows per page** (25, 50 or 100), applied as soon as it is chosen (when scripts are off, **Show** applies it); and, with more than one page, first, previous, "Page N of M", next and last page buttons. Empty: "No target set yet".
- **Attention thresholds in force**: Queue (Review, Quality assessment, Investigation, Impact assessment), Threshold ("N days" or "No threshold"), Since, Set by ("—" when never set).
- **Threshold changes**: every threshold set, newest first: Set, Queue, Threshold, Set by, Reason, with its own **Columns**, footer ("Showing X–Y of N threshold changes"), **Rows per page** and page buttons. Empty: "No threshold set yet", "Without a threshold nothing is counted as waiting too long."

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Change targets** | Always, for quality | Quality | Opens Change targets |
| **Change thresholds** | Always, for quality | Quality | Opens Change thresholds |
| **Columns** (each history) | The history has at least one change | Any viewer | Chooses which columns of that history show and their order, saved for your account |
| **Rows per page** (each history) | The history has at least one change | Any viewer | Choosing 25, 50 or 100 shows that many changes of that history per page, from its page 1; the other history keeps its page and size |
| **Show** (each history) | The history has at least one change and scripts are off | Any viewer | Applies the chosen **Rows per page**, as choosing it does when scripts run |
| Page buttons (each history) | More than one page | Any viewer | First, previous, next and last page of that history; the other history keeps its page and size |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Work | `Target.work` | Lot testing, Stability testing, Reassessment testing, Cleaning verification testing | — | The kind of work: a test of a lot, of a stability pull, of a reassessment of a released lot or of a cleaning sample |
| Target | `Target.days` | Calendar days, 1 to 365 | — | Days from the day a test is assigned to its due date; "No target" when none is set |
| Since / Set | `Target.set_at` | Date and time | — | When the target was set |
| Set by | `Target.set_by` | Person | — | Who set it |
| Reason | `Target.reason` | Text | — | Why it was set |
| Queue | `Threshold.queue` | Review, Quality assessment, Investigation, Impact assessment | — | The kind of queue of items waiting for a signature |
| Threshold | `Threshold.days` | Calendar days, 1 to 365 | — | Days an item may wait before it counts as waiting too long; "No threshold" when none is set |

## Rules and hidden logic

- Targets are append-only: a change adds a new row and the database refuses any edit or deletion of an earlier one. The newest row of a kind is the target in force.
- A test takes the target in force at the moment it was assigned; changing a target never moves a test already assigned. The days are calendar days, without a working-day calendar.
- Thresholds are append-only like targets: the newest row of a queue is the threshold in force, and there is no default. A dashboard reads it when it is opened, so a change applies at once to everything waiting. Review is read by the reviewer dashboard. On the quality dashboard, Quality assessment is read for sampling deviations, sample receipts and storage excursions; Investigation for out-of-specification investigations, monitoring investigations and out-of-trend evaluations; Impact assessment for open impact assessments. Each shows "N waiting over X days"; for a kind with no threshold the dashboard shows only ages.
- **Paging**: each history pages on its own, 25 rows per page by default, or 50 or 100 through its **Rows per page**. Moving one history to another page or size keeps the other where it is. The rows per page of Target changes is remembered for your account; that of Threshold changes is not.
- Assumption: which targets apply, and whether different materials need different ones, are the laboratory's decisions; the page holds one target per kind of work.

## Related pages

- [Work list](/planning/): the due dates the targets give.
- [Figures](/planning/figures/): how reviewed tests kept the due dates.
- Change targets and Change thresholds: reached with **Change targets** and **Change thresholds**.
- [Reviewer dashboard](/dashboard/reviewer/): counts what waits longer than the Review threshold.
- [Quality dashboard](/dashboard/quality/): counts what waits longer than the Quality assessment, Investigation and Impact assessment thresholds.
