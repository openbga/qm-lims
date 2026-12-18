---
title: Quality dashboard
urls: quality:quality_dashboard
views: quality.dashboard.quality
templates: quality/role_dashboard.html, quality/includes/queue.html, quality/includes/figure_comparison.html
models: quality.QualityEventLink, quality.QualityEventDeadline, planning.Threshold, quality.Lot, reporting.Report, sampling.SamplingRecord, sampling.SampleReceipt, stability.StorageExcursion, catalog.SpecificationRevision, catalog.MethodRevision, sampling.SamplingPlanRevision, core.RuleSet, catalog.MethodEvidence, monitoring.Limits, trending.Limits, stability.Protocol, laboratory.Qualification, suppliers.SupplierQualification, laboratory.ContractApproval, validation.UseAcceptance, validation.Rehearsal, analytical.Investigation, impact.Assessment, monitoring.Investigation, trending.Evaluation, stability.Hold, laboratory.Equipment, laboratory.ReagentLot, nonconformances.LabOpsStatus
reviewed: 2026-12-17
summary: What waits for quality: lots you may decide, certificates, assessments, approvals you may sign, open investigations, events due, unassigned signals and dates that block work. Compare the last two complete 90-day periods.
---

## Common tasks

### Decide the lots that are ready

1. In [[Decisions waiting]], select [[Lots awaiting my decision]].
2. Open a lot from the list and sign its release or rejection there.

### Approve what waits for you

1. In [[Approvals waiting for me]], read [[Awaiting my approval]] for the total.
2. Select a kind, such as [[Rule sets]], to open its list with Awaiting my approval set.

### Follow up open investigations

1. In [[Open investigations]], read each count and the part waiting over the threshold.
2. Select a queue name to open the list with that filter set.
3. Open [[Deviations and corrective actions due]] to see shared reminders due through today.
4. On a connected deployment, select [[Open Lab Ops nonconformances]] to follow up on concluded records. Check the time of the last successful status check on each row.

### Pick up signals nobody has taken

1. In [[Unassigned signals]], select a queue to open the alerts, excursions or schedules without an owner.

### Compare the last two 90-day periods

1. Read the two columns in the **Figures** section.
2. Select [[Lots released]], [[Median lot QC time (days)]] or [[Out-of-specification results invalidated]] to open both periods in [[Lots and investigations]].
3. Select the [[Tests reviewed on time]] value in either column to open that period on Planning's **Figures** page.

## Good to know

- Lots to decide and approvals leave out what you may not sign yourself: a lot whose records you made, or a draft you wrote, edited or recorded. Holding other roles does not change that.
- A lot whose release needs a qualification you lack counts: you may reject it. So does a record held by what holds everyone (a hold, a missing reference): open it to see why.
- Each count equals the rows of the list it opens at the time you read it. A queue with nothing waiting stays visible, muted, with a sentence saying so.
- Quality sets the attention thresholds on [[Targets and thresholds]]. Without one, a section shows only ages and says so.
- [[Awaiting my approval]] is the sum of the kinds under it and opens no list. Each kind counts the row its list shows once, even a record with several drafts.

## Purpose

The quality tab of the home page: the lots the signed-in quality person may decide, the approvals they may sign, the laboratory's certificates and assessments waiting for quality, the investigations still open, the signals nobody has picked up and the dates that block work. Below the queues, compare four laboratory figures and open their supporting pages.

## Who can use it

- Sign-in required. Only holders of the **quality** role can open it; every other account receives 403, including admins without the quality role.
- The **Figures** section is shown when the Planning and Analytical modules are installed. Every quality holder can open the pages it links to.
- **New material lot** is shown only to people who also hold the **analyst** role.
- The home address opens the tab chosen last while it is still offered; otherwise the first dashboard held, in the order quality, reviewer, analyst, auditor, admin, so a quality person who is also a reviewer or analyst lands here. Shared demonstration accounts keep no chosen tab.
- Signing is done on the record, not here: the page records nothing and signs nothing.

## Layout

- **Tabs** above the header: **Quality**, then **Reviewer** and **Analyst** when the person holds those roles, then **Auditor** and **Admin** when the person holds those roles, then **QC flow**. A quality person always has at least **Quality** and **QC flow**.
- **Header**: title "Quality dashboard", today's date and week, and **New material lot** for analysts.
- One card per section, in this order (work, then risk, then figures). A queue of a module the deployment does not install is left out (without certificates, both certificate queues).
- Each queue row: its name (a link to its list) and its count. When the count is not zero it also shows a status, "N waiting over X days" where a threshold applies, and the oldest date with a label. At zero the row is muted and gives a sentence.
- Under the queues of Assessments waiting and Open investigations, a muted line when a threshold is not set: "No attention threshold for quality assessment is set, so only ages are shown." (for investigation, impact assessment or both, in the same words).
- **Figures**, last, compares **Latest 90 days** and **Previous 90 days** side by side. A cell shows **No figure** when its value is unavailable. If no measure has both values, the section says “There is nothing to compare.”
- **Calculated** shows when the card was read. The calculation time and queue times include the laboratory zone abbreviation in effect at each instant, even in a repeated hour.
- A section that fails shows a red notice "Not calculated": "This section could not be calculated. The other sections are current: reload the page to try again."

| Section | Queue | Oldest | Opens | Zero sentence |
|---|---|---|---|---|
| Decisions waiting | **Lots awaiting my decision** (status "All results reviewed") | Oldest lot recorded | Material lots, Queue All results reviewed, awaiting my decision | "No lot with every result reviewed awaits your decision." |
| | **Certificates to issue** | Oldest lot recorded | Material lots, Queue Certificates to issue | "Every released lot in use has its certificate." |
| | **Withdrawn certificates, recipients waiting for a notice** | Oldest withdrawal | Certificates, Status Awaiting notification | "Every recipient of a withdrawn certificate has a notice or a statement." |
| Assessments waiting | **Sampling deviations to assess** | Oldest deviation recorded | Sampling lots, Status Awaiting quality assessment | "No sampling deviation awaits assessment." |
| | **Sample receipts to assess** | Oldest receipt | Samples, Status Awaiting quality assessment | "No sample receipt awaits assessment." |
| | **Storage excursions to review** | Oldest recorded | Storage excursions, Status Awaiting review | "No storage excursion awaits review." |
| | **Stability summaries due for review** | Earliest due | Reminders, Kind Stability summaries, Within Today | "No stability summary is due for review." |
| Approvals waiting for me | **Awaiting my approval** (the total, no link), then one row per kind with something waiting: **Specifications**, **Methods**, **Sampling plans**, **Rule sets**, **Method suitability**, **Monitoring limits**, **Trend limits**, **Stability protocols**, **Stability reports**, **Staff and equipment qualifications**, **Supplier qualifications**, **Contract laboratory approvals**, **Intended use**, **Rehearsals** | Oldest | Each kind's list with Awaiting my approval (Awaiting my approval, staff and equipment for qualifications; Awaiting my acceptance for intended use and rehearsals) | "Nothing awaits your approval." |
| Open investigations | **Out of specification, phase I laboratory** / **phase II full-scale** | Oldest opened | Investigations, Status Open, Phase I laboratory / Phase II full-scale | "No investigation is open in this phase." |
| | **Impact assessments open** | Oldest started | Impact assessments, Status Open | "No impact assessment is open." |
| | **Monitoring investigations open** | Oldest opened | Monitoring investigations, Status Open | "No investigation of an excursion or a trend alert is open." |
| | **Out-of-trend evaluations open** | Oldest opened | Out-of-trend evaluations, Status Open | "No out-of-trend evaluation is open." |
| | **Deviations and corrective actions due** | Earliest due date | Deviations and corrective actions due through today | "No linked deviation or corrective action is due." |
| | **Open Lab Ops nonconformances** | Oldest conclusion | Open Lab Ops nonconformances | "No concluded record has a nonconformance last checked as open." |
| Unassigned signals | **Charts with out-of-trend alerts not evaluated** | — | Trend charts, Status Open alerts | "Every out-of-trend alert has an evaluation." |
| | **Monitoring excursions without an investigation** | Oldest sample taken | Monitoring excursions, Status Not investigated | "Every monitoring excursion has an investigation." |
| | **Trend alerts without an investigation** | Oldest sample taken | Monitoring trend alerts, the alerts no investigation covers | "Every monitoring trend alert has an investigation." |
| | **Schedules with missed samples without a reason** | Earliest missed (date) | Monitoring schedules, Status Missed, no reason recorded | "No missed monitoring sample lacks a reason." |
| Dates that block work | **Retest due**, **Expired**, **Retest or expiry within 30 days** | Earliest retest date / Earliest expiry date / — | Material lots, Dates filter | "No lot is due for retest." and similar |
| | **Active holds** | Oldest placed | Holds, Status Active | "No hold is active." |
| | **Equipment overdue for calibration** | Earliest due | Equipment, Status Calibration overdue | "No equipment in service is overdue for calibration." |
| | **Reagent lots past their last day of use, stock left** | Earliest last day of use | Reagents and standards, Status Past last day of use, stock left | "No released reagent lot past its last day of use has stock left." |

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New material lot** | The person also holds the analyst role | Quality and analyst | Opens the New material lot form |
| **Lots released**, **Median lot QC time (days)**, **Out-of-specification results invalidated** | Figures calculated | Quality | Opens Lots and investigations with the same comparison |
| A value under **Tests reviewed on time** | Figures calculated | Quality | Opens Planning’s Figures for the column’s period |
| A queue name | Always (not on Awaiting my approval) | Quality | Opens its list with the filter above |
| **Quality** / **Reviewer** / **Analyst** / **Auditor** / **Admin** / **QC flow** tab | Two or more tabs | Quality | Opens that tab through the home address, which keeps it as the tab chosen |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Lots awaiting my decision | `Lot.state`, `created_at` | Count; oldest recorded | — | Lots in quarantine, sampled, with every result reviewed or accepted from the supplier's certificate (an acceptance that still stands), nothing in progress or awaiting review and no open investigation, that you may release or reject |
| Certificates to issue | `Lot.state`, `Report.state` | Count; oldest recorded | — | Released lots in use (not expired, retest not due, use not ended) with no issued certificate |
| Withdrawn certificates, recipients waiting for a notice | `Report.withdrawn_at`, `ListedRecipient`, `RecipientList.no_recipient_reason` | Count; oldest withdrawal | — | Withdrawn certificates Awaiting notification: a listed recipient has neither a notification nor a signed statement that it cannot be notified, or no one is listed and no reason says why |
| Sampling deviations to assess | `SamplingRecord.deviation`, `recorded_at` | Count of lots; oldest deviation recorded | — | Quarantined lots whose current sampling record has a deviation awaiting assessment |
| Sample receipts to assess | `SampleReceipt.status`, `recorded_at` | Count of samples; oldest receipt | — | Receipts awaiting assessment of samples not disposed of, of lots in quarantine |
| Storage excursions to review | `StorageExcursion.state`, `recorded_at` | Count; oldest recorded | — | Excursions awaiting review |
| Stability summaries due for review | `SummarySchedule.interval_months`, `StabilityReport.signed_at` | Count; earliest due | — | Protocols whose summary review is due today or overdue, as Reminders lists them, including one whose new summary awaits signature (amber, red when one is overdue). Shown only when Planning is installed |
| Stability reports (approvals) | `StabilityReport.state`, `written_at` | Count; oldest written | — | Reports awaiting signature that you did not write |
| Awaiting my approval | — | Count; oldest | — | The sum of the kinds below it; opens no list, since no one list holds every kind |
| Each approval kind | the draft's author, recorder, drafter or editor | Count of rows of its list; oldest drafted or recorded | — | Records awaiting approval or acceptance by someone allowed to sign them, you included; whether each is ready is checked on the record |
| Out of specification, phase I / phase II | `Investigation.phase`, `opened_at` | Count; oldest opened | — | Open investigations in that phase |
| Impact assessments open | `Assessment.state`, `started_at` | Count; oldest started | — | Impact assessments not concluded or withdrawn |
| Open Lab Ops nonconformances | `LabOpsStatus.status`, `Investigation.closed_at`, `Assessment.decided_at` | Count and oldest conclusion | — | Concluded investigations and assessments still open in Lab Ops at the last successful check |
| Monitoring investigations open | `monitoring.Investigation.state`, `opened_at` | Count; oldest opened | — | Open investigations of monitoring excursions and trend alerts |
| Out-of-trend evaluations open | `trending.Evaluation.state`, `opened_at` | Count; oldest opened | — | Open evaluations of out-of-trend alerts |
| Deviations and corrective actions due | `QualityEventDeadline.due_on` | Count and earliest date | — | Current reminders due through today, one per event |
| Unassigned signals | — | Count of charts, excursions, alerts or schedules | — | As the list each opens |
| Dates that block work | `LotDates`, `Hold.state`, calibration due, `ReagentLot.last_use_on` | Count; earliest date | — | As the list each opens |
| Lots released | — | Percent | — | Released out of lots with a signed release or rejection in the period |
| Median lot QC time (days) | — | Calendar days | — | Median time from receipt to a signed release or rejection. Uses the lot’s creation day if there is no receipt |
| Tests reviewed on time | — | Percent | — | Tests reviewed by their due date, out of the tests with a due date reviewed in the period |
| Out-of-specification results invalidated | — | Percent | — | Failing results first submitted in the period that are now invalidated, out of the results now invalidated or confirmed |
| Waiting over X days | `Threshold.days` | Count; calendar days | — | Records waiting since before today less X days |

## Rules and hidden logic

- Dates, counts and figures use the laboratory's display formats. A median of 2.5 days may read 2,5. The dates in the linked period filters stay in YYYY-MM-DD order.
- A marked lot stays out of the reviewed queue while it needs another container, an individual receipt or deviation decision, a reviewed conforming marked result from any individual, or an answer for an ordinary requirement. The lot record names the outstanding work. Signing still checks all disposition requirements.
- A lot whose inspection by lot size needs a receipt check leaves the queue for disposition. Quality must reconcile the inspection first. A person who signed an inspection on a lot cannot sign its disposition.

- **Figures** uses the 90 calendar days through yesterday in the deployment time zone and the 90 days immediately before those. Its links carry those dates. The measures use the same rules as the linked pages and show no targets. The comparison identifies synthetic scenario days, including review dates. The signatures keep their actual signing times.
- **Same rows as the list**: each queue counts through the function its list filters with, so the count equals the rows listed when it is opened. A record signed or changed between the two readings can change it.
- **Lots awaiting my decision** checks that a lot is sampled, no test is in progress or awaiting review, and no investigation is open. An untouched open test can be covered by a signed supplier acceptance that still stands for the current requirement. The lot needs at least one reviewed test or accepted supplier result. A proposal awaiting acceptance or an acceptance that has stopped standing takes the lot out of the queue. Correcting or withdrawing a supplier certificate stops its acceptances from standing. QC flow's **All results reviewed** applies these evidence checks across the laboratory. Signing a release also checks the requirements for each sample, conformity, holds and dates.
- The queue first limits its checks to lots you did not author. It excludes lots where you recorded the receipt, a supplier certificate or its withdrawal, proposed a supplier result, recorded the dates, sampled or recorded a sampling record, received a sample, authored a preparation (including corrections and withdrawals), test data, opened an investigation or wrote an investigative entry, recorded an isolate or an identification, or recorded a foundation result. Recording only an escalation or an authorized retest or resample does not make you an author, so it leaves you eligible on authorship grounds. Release and rejection both require an independent quality signer.
- A lot whose rule sets reserve its release for a qualification you lack still counts: rejecting it takes no qualification. Its release stays refused to you on the lot record, which names the qualification it needs.
- **Approvals** follow each approval's own rule: never the author of a draft rule set, specification, method, sampling plan or stability protocol; never anyone who edited a draft specification, method or sampling plan or a draft of monitoring or trend limits, nor the person who drafted them; never the recorder of method evidence, nor anyone who edited it; never the recorder of a staff, equipment or supplier qualification, a contract laboratory approval, intended use or a rehearsal; never the person a staff qualification is for, nor the recorder of a training record it relies on. Refusals that apply to everyone (a missing reference, an expired qualification, a missing evidence file) are not applied: the record still waits and counts.
- **Staff and equipment qualifications** counts every laboratory qualification waiting that you may approve, for people and for instruments alike, as its list's choice does.
- **Parent records count once**: specifications, methods, sampling plans, monitoring points (monitoring limits), trend charts (trend limits), suppliers and contract laboratories are counted once however many of their drafts or records wait for you, as their lists show them.
- A kind with nothing waiting for you is not listed under Approvals waiting for me; the total says "Nothing awaits your approval." when nothing waits at all.
- **Certificates, assessments, investigations, signals and dates** are the laboratory's, not filtered by who you are: who may sign is checked on each record. Issuing a certificate, for example, refuses an author of the lot's evidence and, where the lot's rule sets reserve it, a signer without the qualification.
- **Withdrawn certificates** leave the queue once each listed recipient has a notification or a signed statement that it cannot be notified, by the same rule as the certificate list's Awaiting notification. A recipient added later brings the certificate back. The software knows only the recipients listed on the certificate.
- **Deviations and corrective actions due** uses the locally recorded dates supplied by the quality system. The same system and number count once across lots and results. Unknown or cleared dates, events without current links and conflicting event types stay out. These reminders do not block work.
- **Open Lab Ops nonconformances** appears only with a configured connection. It counts concluded records linked by that connection after a successful check. A failed check leaves the previous status in use. A check showing Closed removes the record. No attention threshold applies.
- **Thresholds**: Assessments waiting uses the attention threshold for quality assessment; the investigations and evaluations use the one for investigation; impact assessments use the one for impact assessment. They apply at once and are read when the page is opened.
- **Oldest** is the earliest time (or date, for dates and calibrations) in the queue.
- **Failed sections**: each section is calculated alone; a failure is logged and only that section shows the notice.
- **No changes**: nothing is signed or recorded. Only the tab chosen is stored, per user, and only when it was chosen among two or more tabs.
- Not shown here: reagent requalifications and the conclusions quality signs on other records (excursions, holds, shelf life); they are on their own lists.

## Related pages

- [Deviations and corrective actions due](/quality-events/due/) opens the reminders for linked events.
- [QC flow](/flow/): the laboratory-wide queues.
- [Reviewer dashboard](/dashboard/reviewer/) and [Analyst dashboard](/dashboard/analyst/): the other role tabs.
- [Material lots](/lots/): the lots to decide and the dates.
- [Targets and thresholds](/planning/targets/): where quality sets the attention thresholds.
- [Rule sets](/rules/): one of the lists the approvals open.
- [Lots and investigations](/planning/figures/lots-and-investigations/) and [Figures](/planning/figures/) give the evidence behind the dashboard measures.
- [Open Lab Ops nonconformances](/impact/lab-ops/) on connected deployments.
