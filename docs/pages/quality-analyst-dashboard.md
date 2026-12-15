---
title: Analyst dashboard
urls: quality:analyst_dashboard
views: quality.dashboard.analyst
templates: quality/role_dashboard.html, quality/includes/queue.html
models: planning.Plan, analytical.AnalyticalTest, analytical.StartOfTesting, quality.Lot, quality.Sample, quality.Reassessment, sampling.LotAssignment, stability.Pull, monitoring.Schedule, monitoring.Missed, laboratory.TrainingRecord, laboratory.Qualification, core.AuditEvent, laboratory.InstrumentCheckPlan, laboratory.InstrumentCheck
reviewed: 2026-12-15
summary: What an analyst picks up next: your open tests, tests nobody has, tests returned to you, lots to sample, holding times, scheduled samples, instrument checks and your training and qualifications. Each queue opens its list.
---

## Common tasks

### See what to work on next

1. Read the counts in [[My tests]] and [[Not assigned]]: [[Open tests assigned to me]] and [[Open tests with no analyst]].
2. Select a queue name to open the work list with that filter set.
3. Select a test number there to open the test.

### Fix a test returned to you

1. In [[Returned for correction]], select [[Returned to me]].
2. Open the test in the list and correct it.

### Start tests before their holding time ends

1. In [[Holding times]], read [[Not started, holding time ends within 24 hours]].
2. Under [[Soonest to start]], select a test to open it and start testing.

### Check what you must renew

1. In [[My training and qualifications]], select [[Training awaiting my acknowledgement]] to open your records.
2. Select [[My qualifications expiring within 30 days]] to open your qualifications.

### Receive a new lot

1. Select [[New material lot]] at the top right.

## Good to know

- Each count equals the rows of the list it opens at the time you read it. A queue with nothing waiting stays visible, muted, with a sentence saying so.
- "Calculated" at the foot of each section shows when its figures were read. Reload the page for current ones.
- A section that cannot be calculated says "Not calculated" in its place. The other sections are still current.
- The page names only you and records an analyst can already open. Turnaround and right-first-time figures stay on Figures, not here.
- The page stores nothing except the tab you chose last, so the home address opens it again. Shared demonstration accounts keep none.

## Purpose

The analyst's tab of the home page: where work waits for the signed-in analyst and what could stop them recording results. It is a set of queues, each linked to the list that shows its rows.

## Who can use it

- Sign-in required. Only holders of the **analyst** role can open it; every other account receives 403, including admin and quality accounts without the analyst role.
- **New material lot** is shown to analysts, which is everyone who can open this page.
- Choosing a tab keeps it as the one the home address opens next, while it is still offered. Shared demonstration accounts keep none, so each visitor starts on their first dashboard. An analyst who is also a reviewer lands on the **Reviewer** tab, and one who also holds the quality role on the **Quality** tab, not this one.

## Layout

- **Tabs** above the header: **Quality** when the person holds the quality role, then **Reviewer** when the person holds the reviewer role, then **Analyst**, then **Auditor** and **Admin** when the person holds those roles, then **QC flow**. An analyst always has **Analyst** and **QC flow**.
- **Header**: title "Analyst dashboard", today's date and week, and **New material lot**.
- One card per section, in this order. A section whose module is not installed in the deployment is left out.
- Each queue row: its name (a link to its list) and its count; when the count is not zero, where the queue has them, a status label, the parts that need attention first ("2 overdue", "1 due today", "1 ended") and the oldest date. At zero the row is muted and gives a sentence instead.
- **Calculated** shows when the card was read. The calculation time and queue times include the laboratory zone abbreviation in effect at each instant, even in a repeated hour.
- A section that fails shows a red notice "Not calculated": "This section could not be calculated. The other sections are current: reload the page to try again."

| Section | Queue and count | Opens | Zero sentence |
|---|---|---|---|
| My tests | **Open tests assigned to me**. Shows "N overdue", "N due today" and "Oldest due" | Work list, Analyst Assigned to me, Status Open | "No open test is assigned to you." |
| Not assigned | **Open tests with no analyst**. Same parts as above | Work list, Analyst Not assigned, Status Open | "Every open test has an analyst." |
| Returned for correction | **Returned to me**, status "Returned for correction", "Oldest return" with time | Testing list, Status Returned to me | "No test is returned to you for correction." |
| Lots to sample and samples without tests | **Awaiting sampling** (status "Requirements assigned") and **Samples without assigned tests**, each with the oldest lot record date | Material lots, filtered to that queue | "No lot waits to be sampled." / "Every sample has its tests." |
| Holding times | **Not started, holding time ends within 24 hours**, with "N ended" when some have ended; table **Soonest to start** | Work list, Holding time Ends within 24 hours or has ended | "No test's holding time ends within 24 hours." |
| Scheduled samples and instrument checks | **Instrument checks due today or overdue** | Reminders, Kind Instrument checks, Within Today | "No instrument check is due today or overdue." |
| Scheduled samples and instrument checks | **Pulls overdue**, **Pulls due now**, **Monitoring samples due now or missed** | Stability pulls, Status Overdue or Due now; Reminders, Kind Monitoring samples, Within Today | "No stability pull is overdue." / "No stability pull is due now." / "No monitoring sample is due now or missed." |
| My training and qualifications | **Training awaiting my acknowledgement** ("Oldest completed") and **My qualifications expiring within 30 days** ("First last valid day") | Training list, Status Awaiting acknowledgement, Person Mine; Qualifications list, Status Expiring within 30 days, Person Mine | "No training record waits for your acknowledgement." / "None of your qualifications expires within 30 days." |

- **Soonest to start** table: the five tests whose holding time ends first, with Start by (date, time, zone) and, under it, a status: "Ends in ..." or "Holding time ended ... ago". The test's number and code link to the test.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New material lot** | Always on this page | Analyst | Opens the New material lot form |
| A queue name | Always | Analyst | Opens its list with the filters above |
| A test in **Soonest to start** | A test's holding time ends within 24 hours or has ended | Analyst | Opens the test |
| **Quality** / **Reviewer** / **Analyst** / **Auditor** / **Admin** / **QC flow** tab | Always (only the tabs held) | Analyst | Opens that tab through the home address, which keeps it as the tab chosen |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Open tests assigned to me, Open tests with no analyst | `Plan.analyst`, `AnalyticalTest.state` | Count; overdue, due today, oldest due | — | Open tests the work list shows for those filters. Due date is the planner's date, else the turnaround target when assigned. Overdue is before today |
| Returned to me | `AnalyticalTest.state`, `core.AuditEvent` | Count; oldest return time | — | Open tests whose last review action was a return, assigned to you on the work list or submitted by you before the return |
| Awaiting sampling | `LotAssignment.status`, `Lot.state` | Count of lots; oldest lot record date | — | Quarantine lots with requirements assigned and no sample or sampling record yet |
| Samples without assigned tests | `Sample`, `AnalyticalTest` | Count of lots; oldest lot record date | — | Quarantine lots with a sample that has no test assigned |
| Not started, holding time ends within 24 hours | `AnalyticalTest.state`, `StartOfTesting` | Count; number ended | — | Open tests of an in-progress lot, pull or reassessment whose method version states a holding time, testing not started, not a supplier's result, ending within 24 hours of opening the page or already ended |
| Pulls overdue, Pulls due now | `Pull.state`, `Pull.due_date` | Count; oldest due date | — | Scheduled pulls of active stability studies, as the Stability pulls list filters them |
| Instrument checks due today or overdue | `InstrumentCheckPlan`, `InstrumentCheck` | Count and oldest due date | — | In-service instruments with a check due, including checks that allow use while overdue |
| Monitoring samples due now or missed | `monitoring.Schedule`, `monitoring.Missed` | Count; oldest period start | — | The reminders of kind Monitoring samples within Today |
| Training awaiting my acknowledgement | `TrainingRecord.state`, `trainee` | Count; oldest completion date | — | Your training records not yet acknowledged |
| My qualifications expiring within 30 days | `Qualification.state`, `valid_until` | Count; first last valid day | — | Your approved qualifications, in effect, whose last valid day falls within 30 days |

## Rules and hidden logic

- A lot with a signed inspection by lot size leaves Awaiting sampling after a receipt correction. Quality must reconcile its inspection first.

- Queue counts and calendar dates use the laboratory's display formats. Return and holding times still include the time zone.
- **Same rows as the list**: each queue counts through the function its list filters with, so the count equals the list's rows when it is opened. A test assigned or returned between the two readings can change it.
- **Overdue and due today** are the parts of an open-test count whose due date is before today or today (laboratory time zone).
- **Holding times** are read when the page is opened. A test whose requirement a supplier's result stands in for takes no work and is not counted.
- **Order of sections**: work first, then risk. At most seven sections are shown.
- **Failed sections**: each section is calculated alone; a failure is logged and only that section shows the notice.
- **No changes**: the page records nothing and signs nothing. Only the tab chosen is stored, per user, and only when it was chosen among two or more tabs.

## Related pages

- [QC flow](/flow/): the other tab, with the laboratory-wide queues.
- [Quality dashboard](/dashboard/quality/): the quality role's tab, for people holding that role.
- [Reviewer dashboard](/dashboard/reviewer/): the reviewer's tab, for people holding that role.
- [Work list](/planning/): open tests by due date, analyst and instrument.
- [Testing](/testing/): every test, including those returned to you.
- [Material lots](/lots/): lots and their queues.
- [Stability pulls](/stability/pulls/) and [Reminders](/planning/reminders/): scheduled work.
- [Training](/laboratory/training/) and [Qualifications](/laboratory/qualifications/): your records.
