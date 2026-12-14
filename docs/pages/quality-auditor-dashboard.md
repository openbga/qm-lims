---
title: Auditor dashboard
urls: quality:auditor_dashboard
views: quality.dashboard.auditor
templates: quality/role_dashboard.html, quality/includes/queue.html
models: validation.PeriodicReview, validation.ReviewFinding, validation.UseAcceptance, validation.Rehearsal
reviewed: 2026-12-14
summary: Use the Auditor tab to check periodic reviews, open findings, release changes since intended-use acceptance and rehearsals awaiting quality acceptance.
---

## Common tasks

### Follow up on findings

1. Select [[Auditor]] from the home tabs.
2. Select [[Open findings]] or [[Overdue findings]] to see the matching rows.
3. Open a finding number to reach the Findings section of its periodic review.

### Check the release and scheduled reviews

1. Under [[Intended use]], open the accepted record to read the running and accepted release IDs and the changes in approved configuration.
2. Under [[Periodic reviews]], select a review kind to open the review in progress or the conclusion that set its next due date.
3. Select [[Awaiting quality acceptance]] to open the matching rehearsals.

## Good to know

- The laboratory’s date format applies to [[Due date]] and [[Accepted on]]. [[Oldest recorded]] keeps the time and time zone so you can match it to the first open finding.
- A finding due today is open and becomes overdue tomorrow if it is still open.
- A first review can be in progress with its due date shown as [[Not set]].
- [[Release matches]] means only that the release IDs agree, so it is not shown as a success. Configuration changes are on the intended-use record.

## Purpose

See the laboratory's periodic review schedule and the records requiring oversight.

## Who can use it

Signed-in users with the auditor role. Other signed-in users receive 403 at the dashboard address and have no Auditor tab. Holding the admin role as well offers both Auditor and Admin. Destinations check their own permissions.

## Layout

The home page offers Quality, Reviewer, Analyst, Auditor and Admin in that order for held roles, then QC flow. Home opens the last tab chosen while it is still available, or the first held dashboard. Each section shows when it was **Calculated**. Unavailable modules hide their sections. A section that fails shows **Not calculated** and can be retried by reloading.

| Section | What it shows |
|---|---|
| Periodic reviews | Up to one review per kind, with its next due date and status, or a message when none are scheduled or in progress. |
| Findings | Open and overdue counts with separate links, and the oldest open finding's recording time. Empty counts give a message. |
| Intended use | The accepted record and date, with **Release matches**, **Release changed** or **Release cannot be compared**. If there is no current acceptance, **No accepted intended use** appears. |
| Rehearsals | The number awaiting quality acceptance or a message when none are waiting. |

**Calculated** shows when the card was read. The calculation time and queue times include the laboratory zone abbreviation in effect at each instant, even in a repeated hour.

## Actions

| Action | Result |
|---|---|
| Select a home tab | Opens the tab and saves the choice for the account, except on shared demonstration accounts. |
| Select a periodic review kind | Opens the ongoing review or the conclusion that set the due date. |
| Open findings | Opens Findings with Status set to Open, oldest recorded first. |
| Overdue findings | Opens Findings with Status set to Overdue, oldest recorded first. |
| Select the accepted record number | Opens the intended-use record with release and configuration details. |
| Awaiting quality acceptance | Opens Rehearsals with Status set to Awaiting acceptance. |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Due date | `PeriodicReview.next_due` | Date | — | Next due date from the latest conclusion of that kind, or Not set for a first open review. |
| Open findings | `ReviewFinding.state` | Count | — | All findings still open, including findings in concluded reviews. |
| Overdue findings | `ReviewFinding.state`, `ReviewFinding.due_on` | Count | — | Open findings with a due date before today in the laboratory's time zone. |
| Oldest recorded | `ReviewFinding.recorded_at` | Local date and time | — | Earliest recording time among open findings. |
| Accepted on | `UseAcceptance.accepted_at` | Date | — | Acceptance date in the laboratory's time zone. |
| Release state | `UseAcceptance.accepted_release` and the running release | Status | — | Compares the two IDs only: **Release matches** (neutral), **Release changed** (warning) or **Release cannot be compared** when either ID is unstated. Approved configuration is not compared here. |
| Awaiting quality acceptance | `Rehearsal.state` | Count | — | Rehearsals recorded and still awaiting acceptance. |

## Rules and hidden logic

The periodic review schedule uses the Reminders rule, with every scheduled date shown and a first open review included. An open successor shows **In progress**. The acceptance comparison uses the single currently accepted intended-use record. Counts use the same filters as their lists and cover all pages. The dashboard reads current records without recording signatures or audit events.

## Related pages

- [Findings](/validation/reviews/findings/)
- [Periodic reviews](/validation/reviews/)
- [Intended use](/validation/)
- [Rehearsals](/validation/rehearsals/)
- [QC flow](/flow/)
