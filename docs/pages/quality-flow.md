---
title: QC flow
urls: quality:flow
views: quality.dashboard.flow
templates: quality/dashboard.html, quality/includes/queue.html
models: planning.Plan, planning.Target, reporting.RecipientNotification, reporting.ListedRecipient, reporting.RecipientList, stability.Hold, quality.Lot, quality.LotDates, quality.Reassessment, quality.Sample, quality.LotReceipt, quality.SupplierCertificate, quality.SupplierResultAcceptance, sampling.LotAssignment, sampling.SamplingRecord, sampling.DeviationReview, analytical.AnalyticalTest, analytical.Investigation, reporting.Report, stability.Pull, laboratory.ReagentLot
reviewed: 2026-12-17
summary: The QC flow board. See what waits at each step from a received lot to its certificate of analysis, open a queue's list, and find recently received lots.
---

## Common tasks

### See where work is waiting

1. Read the counts in [[Work in progress]]: one per step, from lots to certificates.
2. Select a step to jump to its queues, then a queue name to open its list.

### Open a recently received lot

1. Find it under [[Recently received lots]] and select its lot number.
2. Select [[Material lots]] to see every lot.

### See lots due for a retest

1. Under [[Retest, stability and laboratory]], select [[Retest due]] or [[Reassessments open]] to open the lots, or [[Impact assessments open]] to open the assessments.

### See tests past their due date

1. Under [[Retest, stability and laboratory]], select [[Tests overdue]] to open the work list.

### Start a new lot

1. Select [[New material lot]] (analysts only).

## Good to know

- A lot can wait in two queues at once, so a step's count can be more than the number of lots in it.
- A released lot leaves Retest due when a reassessment gives it a later retest date or ends its use.
- The home page opens the last chosen tab or the first available role dashboard. Select [[QC flow]] from the home tabs to return to this board.
- A queue and its linked list use the same filters. The count can change if a record changes between visits.
- "All results reviewed" is not QC disposition: the lot record lists anything still in the way.

## Purpose

The QC flow board shows where lots, samples, results, reviews, decisions and certificates wait. Open the matching list from each queue.

## Who can use it

- Sign-in required; signed-out visitors go to the sign-in page.
- The home address `/` opens the last chosen tab while it is still offered. Otherwise it checks for Quality, Reviewer, Analyst, Auditor and Admin in that order and opens the first available tab. Shared demonstration accounts keep no chosen tab.
- Viewing requires one of the roles **analyst**, **reviewer**, **quality**, **admin** or **auditor**. Signed-in accounts without one are sent to [Account access](/accounts/access/). Superuser status does not bypass this check.
- **New material lot** is shown only to **analysts**.

## Layout

- **Tabs** above the header, only for people holding a role dashboard (**Quality** for the quality role, then **Reviewer** for reviewers, then **Analyst** for analysts, then **Auditor** and **Admin** when the person holds those roles, then **QC flow**); the current tab is highlighted.
- **Header**: title "QC flow" with today's date and week (laboratory time zone), and **New material lot** for analysts.
- **Work in progress** card, with the total of every queue: a band of six steps (Lots, Samples, Results, Review, Disposition, Certificates), each with its count and a link to its lane; then the six lanes, left to right. Each lane lists its queues in a fixed order; each queue shows its name (a link when a list shows it), its count and, when something waits, a status label and the date of the oldest item ("Oldest YYYY-MM-DD").
- **Recently received lots** card: the eight newest lot records with Lot, Status, Material and Where it is, and **Material lots** to open the full list. Empty: "No material lots yet" with "Receive a lot to start the quality journey." and, for analysts, **New material lot**.
- **Retest, stability and laboratory** card beside it: Retest due, Reassessments open, Impact assessments open, Tests overdue, Pulls overdue, Pulls due now, Pulls awaiting acceptance, Active holds, Calibration overdue, Reagent lots awaiting release.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New material lot** | Analyst role | Analyst | Opens the New material lot form |
| A step in the band | Always | Any viewer | Moves to that step's lane on the page |
| A queue name | The queue has a matching list | Any viewer | Opens the list, filtered where a filter exists |
| Lot number link | One per recent lot | Any viewer | Opens the lot record |
| **Material lots** | Always | Any viewer | Opens the full list of lots |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Requirements not assigned | `Lot.state`, `LotAssignment` | Count; oldest lot record date | — | Lots in Quarantine with no requirement assignment. Opens Material lots filtered to this queue |
| Applicability hold | `LotAssignment.status` | Count | — | Quarantine lots whose latest assignment is an applicability hold. Opens Material lots filtered to this queue |
| Supplier certificate not recorded | `LotReceipt.source`, `SupplierCertificate` | Count | — | Quarantine lots received from a supplier with no current (not corrected, not withdrawn) supplier certificate. Information only, not a gate. Opens Material lots filtered to this queue |
| Awaiting sampling | `LotAssignment.status`, `Sample`, `SamplingRecord` | Count | — | Quarantine lots with requirements assigned and no sample or sampling record yet. Opens Material lots filtered to this queue |
| Sampling deviations to assess | `SamplingRecord.deviation`, `DeviationReview.status` | Count of lots | — | Quarantine lots with a current sampling record whose deviation quality has not yet assessed. Opens Sampling filtered to "Awaiting quality assessment" |
| Sample receipts to assess | `SampleReceipt.status` | Count; oldest receipt recorded | — | Receipts awaiting quality's assessment, of samples not disposed of, of lots in Quarantine; the oldest is the time the receipt was recorded. The same rows the Samples list shows under "Awaiting quality assessment". In the Samples lane, after Sampling deviations to assess. Opens Samples filtered to it |
| Samples without assigned tests | `Sample`, `AnalyticalTest` | Count of lots | — | Quarantine lots with a sample that has no test assigned and whose receipt neither awaits assessment nor was rejected. Opens Material lots filtered to this queue |
| Tests open | `AnalyticalTest.state` | Count; oldest `created_at` | — | Tests that are Open, lot and stability tests alike. Opens Tests filtered to Open |
| Out of specification, investigation open | `Investigation.phase` | Count; oldest `opened_at` | — | Investigations not closed, lot and stability alike. Opens Investigations filtered to open ones |
| Retests and resamples not done | `AnalyticalTest.kind`, `state` | Count | — | Retest and resample tests still Open or Awaiting review. Opens Tests filtered to "Retests and resamples not done" |
| Awaiting review | `AnalyticalTest.state` | Count; oldest `evaluated_at` | — | Tests Awaiting review, lot and stability tests alike. Opens Tests filtered to it |
| Supplier results awaiting acceptance | `SupplierResultAcceptance.state` | Count of lots | — | Quarantine lots with a supplier result proposed in place of a test and not yet accepted. Opens Material lots filtered to this queue |
| All results reviewed | `LotAssignment.status`, `AnalyticalTest.state`, `Investigation.phase`, `SupplierResultAcceptance.state` | Count | — | Shown as "Complete". Quarantine lots with requirements assigned and a sample taken, at least one reviewed test or supplier result accepted in place of a test, no test awaiting review, no open test except an untouched one whose requirement a supplier result answers, no supplier result awaiting acceptance, no acceptance that no longer stands (for example after its certificate record was corrected) and no open investigation (the release gate's reading of tests and supplier results). Opens Material lots filtered to this queue. It does not check every disposition gate |
| Blocked by an investigation | `Investigation.phase`, `outcome` | Count | — | Shown as "Blocked". Quarantine lots with an open investigation or one that confirmed an out-of-specification result. Opens Material lots filtered to this queue |
| Certificates to issue | `Lot.state`, `Report.state`, `LotDates`, `Reassessment` | Count | — | Released lots with no issued certificate of analysis that can take one: not expired, retest date (in force) not reached, use not ended. A lot whose certificates were all withdrawn counts again. Opens Material lots filtered to this queue |
| Withdrawn, recipients waiting for a notice | `Report.state`, `ListedRecipient`, `RecipientList.no_recipient_reason`, `RecipientNotification` | Count of certificates; oldest `withdrawn_at` | — | Shown with the status "Awaiting notification". Withdrawn certificates with a listed recipient that has neither a notification nor a signed statement that it cannot be notified, or that list no one with no reason why; the certificate list's own rule. Opens Certificates filtered to Awaiting notification |
| Active holds | `Hold.state` | Count; oldest `placed_at` | — | Active stability holds of any lot or reserve; an active hold on a lot blocks its QC disposition. Opens Holds filtered to active ones |
| Retest due | `Lot`, `LotDates.retest_on`, `Reassessment` | Count of lots; oldest retest date in force | — | Shown with the status "Retest due". Lots in Quarantine or Released whose retest date in force is today or earlier, whose expiry date is not past and whose use has not ended. A suitable reassessment moves the date later. Opens Material lots with the Dates filter Retest due |
| Reassessments open | `Reassessment.state` | Count of lots; oldest lot record date | — | Shown with the status "Reassessment open". Lots in Quarantine or Released with a reassessment open. Opens Material lots with the Dates filter Reassessment open |
| Impact assessments open | `Assessment.state` | Count of assessments; oldest `started_at` | — | Shown with the status "Open". Impact assessments not yet concluded or withdrawn. Opens Impact assessments filtered to Open |
| Tests overdue | `Plan.due_on`, `Target.days`, `AnalyticalTest.state` | Count of tests; oldest due date | — | Shown with the status "Overdue". Tests open or awaiting review whose due date (a planner's date, else the turnaround target in force when the test was assigned) is before today. Opens the Work list filtered to Overdue |
| Pull and laboratory queues | `Pull`, `Equipment`, `ReagentLot` | Counts | — | Each the filter of the list it opens (Stability pulls, Equipment, Reagent lots), over every pull, item or reagent lot that list shows. Pulls of a closed (terminated) study are never due or awaiting acceptance |

## Rules and hidden logic

- Applicability hold includes a lot whose inspection by lot size needs a new check after a receipt correction. Until quality reconciles it, the lot cannot count as awaiting sampling or ready for disposition.
- A marked lot stays out of the reviewed queue while it needs another container, an individual receipt or deviation decision, a reviewed conforming marked result from any individual, or an answer for an ordinary requirement. The lot record names the outstanding work. Signing still checks all disposition requirements.

- Stage totals, queue counts and calendar dates use the laboratory's display formats. A change in date format leaves the laboratory day and week unchanged.
- **QC flow** shows the oldest day. A role dashboard can also show the time, including its laboratory zone abbreviation.
- **Count and oldest date** come from the same filters the linked list uses. **All results reviewed** also checks supplier evidence for the lots that pass its other filters.
- **Every queue opens its list**: each queue name is a link, and its count is the number of rows that list shows. Queues that open a list of lots count lots (a lot with two untested samples counts once).
- **Scope**: counts cover the whole laboratory for every reader role; there is no per-user restriction. Tests open, Awaiting review and open investigations include stability testing, as their lists do.
- **Step totals**: a step's count is the sum of its queues; a lot can be counted in more than one queue.
- **Where it is** (recent lots): derived from the lot's requirement assignment, samples, test states, decision and issued certificates; see Material lots.
- **No changes**: the page records nothing and signs nothing.

## Related pages

- [Quality dashboard](/dashboard/quality/), [Reviewer dashboard](/dashboard/reviewer/), [Analyst dashboard](/dashboard/analyst/), [Auditor dashboard](/dashboard/auditor/) and [Administrator dashboard](/dashboard/admin/): the role tabs.
- [Material lots](/lots/): every lot, with search, status and queue filters.
- [Sampling](/sampling/): requirement assignments and sampling records.
- [Testing](/testing/): tests, batches and investigations.
- [Certificates](/reports/): certificates of analysis.
- [Work list](/planning/): open tests by due date, analyst and instrument.
