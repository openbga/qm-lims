---
title: Reviewer dashboard
urls: quality:reviewer_dashboard
views: quality.dashboard.reviewer
templates: quality/role_dashboard.html, quality/includes/queue.html
models: planning.Threshold, analytical.AnalyticalTest, monitoring.Sample, monitoring.Isolate, analytical.Isolate, stability.Pull, quality.Lot, quality.SupplierResultAcceptance, laboratory.Calibration, laboratory.ReagentLot
reviewed: 2026-12-14
summary: What waits for a reviewer's signature: tests, monitoring samples, isolate identifications, stability pulls, supplier results, calibrations and reagent lots, how long each has waited, and what you cannot sign yourself.
---

## Common tasks

### See what to review next

1. Read the counts in [[Tests to review]] and the other sections. Each queue leaves out what you may not sign yourself.
2. Select a queue name to open its list with that filter set.
3. Select a record there to open it. Sign it there once nothing it waits for remains, such as quality accepting a late start or the review of a pull's other tests.

### Find what has waited too long

1. In [[Waiting too long]], read [[Waiting longer than]] the threshold.
2. Under [[Oldest waiting]], select a record to open it.

### See tests you cannot review

1. In [[Not mine to sign]], select [[Tests awaiting review whose data I recorded]].
2. Another reviewer must review those tests.

### Receive a new lot

1. Select [[New material lot]] at the top right (shown when you also hold the analyst role).

## Good to know

- A queue leaves out what you may not sign yourself: a record whose data you recorded and, for a test whose method asks for it, a method you are not currently qualified to review.
- Each count equals the rows of the list it opens at the time you read it. A queue with nothing waiting stays visible, muted, with a sentence saying so.
- Quality sets the attention threshold on [[Targets and thresholds]]. Without one, only the oldest age is shown.
- A record nobody may sign yet (a late start quality has not accepted, a pull's tests not all reviewed, a medium's growth check) still counts and ages: it waits.
- "Calculated" at the foot of each section shows when its figures were read. Reload the page for current ones.

## Purpose

The reviewer's tab of the home page: what waits for the signed-in reviewer's signature, how long it has waited, and what is waiting that the reviewer may not sign. It is a set of queues, each linked to the list that shows its rows. No figures are shown here; Figures has them.

## Who can use it

- Sign-in required. Only holders of the **reviewer** role can open it; every other account receives 403, including admin and quality accounts without the reviewer role.
- **New material lot** is shown only to people who also hold the **analyst** role.
- The home address opens the first dashboard held, in the order quality, reviewer, analyst, auditor, admin: a reviewer who is also an analyst lands here, but one who also holds the quality role lands on the [Quality dashboard](/dashboard/quality/). A tab chosen last is opened instead while it is still offered. Shared demonstration accounts keep none.
- Signing is done on the record, not here: the page records nothing and signs nothing.

## Layout

- **Tabs** above the header: **Quality** when the person holds the quality role, then **Reviewer**, then **Analyst** when the person holds the analyst role, then **Auditor** and **Admin** when the person holds those roles, then **QC flow**. A reviewer always has at least **Reviewer** and **QC flow**.
- **Header**: title "Reviewer dashboard", today's date and week, and **New material lot** for analysts.
- One card per section, in this order (work first, then risk). A section whose module is not installed in the deployment is left out.
- Each queue row: its name (a link to its list) and its count. When the count is not zero it also shows the parts that need attention first (red "N out of specification", "N overdue", amber "N due today", "N waiting over X days"), then the oldest date with a label. At zero the row is muted and gives a sentence.
- **Calculated** shows when the card was read. The calculation time and queue times include the laboratory zone abbreviation in effect at each instant, even in a repeated hour.
- A section that fails shows a red notice "Not calculated": "This section could not be calculated. The other sections are current: reload the page to try again."

| Section | Queue | Oldest | Opens | Zero sentence |
|---|---|---|---|---|
| Tests to review | **Tests awaiting my review**, with "N out of specification", "N overdue", "N due today" | Oldest submission | Testing, Status Awaiting my review | "No test awaits your review." |
| Monitoring samples and isolates | **Monitoring samples awaiting my review** | Oldest readings | Monitoring samples, Status Awaiting my review | "No monitoring sample awaits your review." |
| | **Identifications of test isolates awaiting my review** | Oldest | Isolates of tests, Status Awaiting my review | "No identification of a test isolate awaits your review." |
| | **Identifications of monitoring isolates awaiting my review** | Oldest | Monitoring isolates, Status Awaiting my review | "No identification of a monitoring isolate awaits your review." |
| Stability pulls | **Pulls awaiting my acceptance** | Oldest pulled (date) | Stability pulls, Status Awaiting my acceptance | "No stability pull awaits your acceptance." |
| Supplier results | **Lots with supplier results awaiting my acceptance** | Oldest proposal | Material lots, Queue Supplier results awaiting my acceptance | "No supplier result awaits your acceptance." |
| Laboratory records to accept | **Calibrations awaiting my acceptance** | Oldest recorded | Calibrations, Status Awaiting my acceptance | "No calibration awaits your acceptance." |
| | **Reagent lots awaiting my release** | Oldest recorded | Reagents and standards, Status Awaiting my release | "No reagent or standard lot awaits your release." |
| Waiting too long | **Waiting longer than N days** | — | No link | "Nothing you may sign has waited longer than N days." |
| Not mine to sign | **Tests awaiting review whose data I recorded**, status "Another reviewer must review them" | Oldest submission | Testing, Status Awaiting review, mine | "No test awaiting review holds data you recorded." |

- **Waiting too long** has two parts. The row **Waiting longer than N days** (status "Beyond the attention threshold") counts the records of every queue above that have waited more than N calendar days. Without a threshold, the row reads "Waiting longer than the attention threshold" with 0 and the sentence "No attention threshold for review is set, so only ages are shown."
- Under it, the table **Oldest waiting** lists the five oldest records across all queues, with **Waiting since** (date, time, zone; a pull shows its day only) and, under it, "Waiting N days" or "Waiting since today". Older than the threshold it is amber. A test is named by its number and test code (T-5 · identity); a calibration by its equipment; other records by their own name.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New material lot** | The person also holds the analyst role | Reviewer and analyst | Opens the New material lot form |
| A queue name | Always (not on Waiting too long) | Reviewer | Opens its list with the filter above |
| A record in **Oldest waiting** | Something waits | Reviewer | Opens the test, sample, isolate, pull, lot, calibration's equipment or reagent lot |
| **Quality** / **Reviewer** / **Analyst** / **Auditor** / **Admin** / **QC flow** tab | Always (only the tabs held) | Reviewer | Opens that tab through the home address, which keeps it as the tab chosen |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Tests awaiting my review | `AnalyticalTest.state`, `conforms` | Count; oldest submission time | — | Tests Awaiting review you may review. Due is the planner's date, else the turnaround target. Overdue is before today |
| Monitoring samples awaiting my review | `monitoring.Sample.state`, `readings_at` | Count; oldest readings time | — | Samples awaiting review you did not take, log, record readings for, or record or correct any reading of |
| Identifications ... awaiting my review | `Isolate`, `IsolateIdentification`, `Identification` | Count; oldest identification time | — | Isolates whose current identification awaits review and you recorded neither the isolate nor that identification |
| Pulls awaiting my acceptance | `Pull.state`, `pulled_on` | Count; oldest pulled date | — | Pulled pulls of active studies in which you took no part |
| Lots with supplier results awaiting my acceptance | `SupplierResultAcceptance.state`, `proposed_at` | Count of lots; oldest proposal | — | Quarantined lots with a proposed supplier result you may accept |
| Calibrations awaiting my acceptance | `Calibration.state`, `recorded_at` | Count; oldest recorded | — | Calibrations awaiting acceptance that you did not record |
| Reagent lots awaiting my release | `ReagentLot.state`, `recorded_at` | Count; oldest recorded | — | Lots awaiting release in whose receipt and checks you took no part |
| Waiting longer than N days | `Threshold.days` | Count; calendar days | — | Records waiting before today less N days, set for the review queue by quality |
| Tests awaiting review whose data I recorded | `AnalyticalTest.state` | Count; oldest submission time | — | Tests awaiting review whose data you recorded or submitted |

## Rules and hidden logic

- Queue counts, waiting days and calendar dates use the laboratory's display formats. An entry with a recorded time still includes its time zone.
- **Same rows as the list**: each queue counts through the function its list filters with, so the count equals the rows listed when it is opened. A record signed or changed between the two readings can change it.
- **What is left out**: a record the signing itself would refuse you in particular, such as one whose data you recorded. A test stays in your queue only when none of its observations, submission, batch QC, raw data files, plates started or ended, start of testing, sample used or its withdrawal is yours and, where its method version asks for qualified reviewers, you hold a current qualification to review that method. Pulls, supplier results, calibrations, reagent lots and isolates apply their own authorship rule, listed on their lists.
- **Refusals that apply to everyone** (an expired reagent, a missing growth-promotion check, an excursion awaiting review, closed isolates) are not applied here: the record still awaits review and still counts.
- **Threshold**: one for all queues, the attention threshold for Review that quality sets on Targets and thresholds. The dashboard reads it when the page opens. The threshold does not change what a queue counts: a queue with nothing you may sign shows its zero sentence.
- **Oldest** is the earliest time the records in the queue began waiting. A pull records only the day it was pulled.
- **Failed sections**: each section is calculated alone; a failure is logged and only that section shows the notice.
- **No changes**: nothing is signed or recorded. Only the tab chosen is stored, per user, and only when it was chosen among two or more tabs.

## Related pages

- [QC flow](/flow/): the other tab, with the laboratory-wide queues.
- [Quality dashboard](/dashboard/quality/): the quality role's tab, for people holding that role.
- [Analyst dashboard](/dashboard/analyst/): the analyst's tab, for people holding that role.
- [Testing](/testing/): tests, including those awaiting your review.
- [Targets and thresholds](/planning/targets/): where quality sets the attention threshold.
- [Material lots](/lots/), [Stability pulls](/stability/pulls/): lists some queues open.
