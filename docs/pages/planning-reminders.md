---
title: Reminders
urls: planning:reminders
views: planning.views.reminders
templates: planning/reminders.html
models: monitoring.Schedule, monitoring.Missed, trending.Limits, trending.EvaluationAlert, monitoring.Reading, monitoring.Sample, monitoring.Covered, analytical.AnalyticalTest, catalog.ProficiencyParticipation, laboratory.Equipment, laboratory.Calibration, laboratory.ReagentLot, laboratory.Qualification, stability.Pull, stability.Study
reviewed: 2026-12-01
summary: What falls due soon: calibrations, pulls, reagent lots, qualifications, proficiency testing, scheduled monitoring samples, and trend alerts, excursions and missed samples not yet looked into. Each row opens the record.
---

## Common tasks

### See what falls due this month

1. Open the page: it lists what falls due in the next 30 days, earliest first, overdue items first.
2. Select a row to open the equipment, the stability pull, the reagent lot, the qualification, the proficiency testing participation, the trend chart, the monitoring sample or the sampling schedule.

### Look further ahead or at one kind

1. Choose [[Within]] (7 to 90 days) or a [[Kind]] and select [[Apply]].

## Good to know

- Nothing is sent: open this page or the dashboard to see reminders.
- Overdue calibrations, pulls and proficiency testing rounds stay listed until resolved, as does an out-of-trend alert (lot or stability result) until an evaluation covers it. Expired lots get a notice.
- A pull counts once its window opens within the days shown, even if its due date is later.
- A scheduled monitoring sample missed stays listed, whatever the window, until someone records why on its schedule.
- A qualification is listed only until an approved renewal for the same person or instrument, activity and work takes over, so renewing it removes the reminder.

## Purpose

A dated list of laboratory work that falls due: calibrations of equipment in service, scheduled pulls of active stability studies and released reagent and standard lots reaching their last day of use, approved qualifications reaching their last valid day, proficiency testing results due to a provider, samples that monitoring schedules make due, and out-of-trend alerts, of release or stability results, that no evaluation covers yet, monitoring excursions and monitoring trend alerts that no investigation covers yet and scheduled monitoring samples missed with no reason recorded, so they can be planned before they block work.

## Who can use it

- Sign-in required. The roles **analyst**, **reviewer**, **quality**, **admin** and **auditor** can open it; other accounts receive 403. The page changes nothing.

## Layout

- **Section tabs** (Work list, Workload, Reminders, Figures and Reviewed tests (these two not for analysts), Turnaround targets), title, today's date and the introduction, which names the last day shown.
- A red notice when released reagent or standard lots are already past their last day of use, with **Open the lots past expiry** (shown for All reminders and Reagents and standards).
- The toolbar: **Within** and **Kind**, **Apply**, and **Clear all** when a filter differs from the default.
- The table: **Reminder** (the equipment, pull, lot, qualification, participation, alert, sample or schedule, with a detail line), **Date**, **Kind**, **Status**. Empty: "Nothing falls due in this window".

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| A reminder | Always | Any reader | Opens the equipment record, the stability pull, the reagent lot, the qualification, the proficiency testing participation, the trend chart, the monitoring sample or the sampling schedule |
| **Open the lots past expiry** | Released lots are past expiry | Any reader | Opens Reagents and standards filtered to Released but expired |
| **Apply** / **Clear all** | Always / a filter is set | Any reader | Changes the window or kind / returns to 30 days, all kinds |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Within | — | 7, 14, 30, 60 or 90 days | No | How far ahead to look; default 30 days |
| Kind | — | Choice | No | All reminders; Calibrations; Stability pulls; Reagents and standards; Qualifications; Proficiency testing; Out-of-trend alerts; Monitoring excursions; Monitoring trend alerts; Monitoring samples |
| Date | `Calibration.due_date`, `Pull.due_date`, `ReagentLot.expiry_date`, `Qualification.valid_until`, `ProficiencyParticipation.results_due` | Date | — | Calibration valid until, the pull's due date, the lot's last day of use, the qualification's last valid day, the day proficiency testing results are due, the day the review of an out-of-trend result was signed, the day a monitoring sample with an excursion or trend alert was taken, or the first day of a scheduled sample's period; the list is sorted by it |
| Status | — | Status | — | Calibration: "Overdue by N days", "Due today", "Due in N days". Pull: "Overdue: window closed …", "Due now, until …", "Window opens in N days". Lot: "Expires today", "Expires in N days". Qualification: "Last valid day today", "Expires in N days". Out-of-trend alert: "Not evaluated" (red). Monitoring excursion: "Not investigated" (red beyond an action limit, amber beyond an alert level). Monitoring trend alert: "Not investigated" (amber). Monitoring sample: "Missed, no reason recorded" (red), "Due today" or "Due now, until DATE" (amber), "Due from DATE" (neutral) |

## Rules and hidden logic

- Calibrations: equipment in service whose latest counting calibration passed and was accepted, valid until today plus the window or earlier (overdue included).
- Stability pulls: scheduled pulls of active studies whose window (due date ± the time point's window days) opens by the last day shown, including pulls due now and overdue ones, as on the Stability pulls list.
- Reagents and standards: released lots whose last day of use is from today to the last day shown. Lots already past it are counted in the notice only.
- Qualifications: approved qualifications of people and of instruments that are in effect today and whose last valid day is from today to the last day shown. The row reads "QUAL-n · activity" with the person (or the asset ID), "performing the work", "reviewing results" or "intended use", and the last valid day. Revoked, expired and not-yet-started qualifications are not listed, nor those of an inactive account or of equipment out of service. One is also left out when an approved qualification of the same person or instrument, for the same activity (any case) and the same work, starts by the day after its last valid day and runs past it. The status is amber within 7 days.
- Proficiency testing: open participations whose day results were reported is not recorded yet and whose results due day is on or before the last day shown, with no earlier limit, so overdue ones stay. The row reads "PT-n · method code" with "<provider>, <round>: results due <date>"; the date column is the results due day. Status: "Overdue by N days" (red), "Due today" (amber), "Due in N days" (amber within 7 days, otherwise neutral). Participations with a report, under review, in follow-up, closed or cancelled are not listed.
- Out-of-trend alerts: results that conform to their specification, broke a rule of the trend chart's limits or rules in force when their review was signed, and are covered by no evaluation. They are listed whatever the window, with no earlier limit. The row reads "TC-n · T-n" with "<test name> of <material code>, lot <lot number>: <value> <unit>. <rules broken>"; for a stability result it reads "<test name> at <storage condition> of <protocol code>, study <study> at <time point>: <value> <unit>. <rules broken>", the rules with their figures. The date column is the day the review was signed. Status: "Not evaluated" (red). The row opens the chart. An alert leaves the list once an evaluation covers it, even while that evaluation is open.
- Monitoring excursions: current readings of monitoring samples beyond an alert level or an action limit that no investigation covers, listed whatever the window, with no earlier limit. The row reads "POINT-CODE · MS-n" with "<parameter> at <area>: <reading> <unit>, beyond the action limit" (or "alert level"); the date column is the day the sample was taken, and the row opens the sample. An excursion leaves the list once an investigation covers it, even while that investigation is open.
- Monitoring trend alerts: readings of monitoring samples that completed the pattern of a trend rule of their limits version and that no investigation covers, listed whatever the window, with no earlier limit. The row reads "POINT-CODE · MS-n" with "<parameter> at <area>: <reading> <unit>. <what the rules found>."; the date column is the day the sample was taken, and the row opens the sample. Status: "Not investigated" (amber). An alert leaves the list once an investigation covers it, even while that investigation is open.
- Monitoring samples: for each sampling schedule in use, its next sample: the period under way while no sample of the point in the schedule's state has met it, or the next period when it starts by the last day shown. Also listed, whatever the window and even for an ended schedule, each period that ended with no sample and no reason recorded. The row reads "POINT-CODE · SCH-n" with "<frequency>, <state>, at <area>: one sample in <period>" ("no sample in <period>" when missed); the date column is the period's first day and the row opens the schedule. "Due now, until DATE" names the period's last day. Once a reason is recorded, the missed period leaves the list.
- Dates are calendar days in the deployment time zone. Twenty-five rows per page by default.
- Not enforced by this page: no message, e-mail or task is created, and nothing here stops work; the result pages check equipment, calibration and lots when they are used.

## Related pages

- [Equipment](/laboratory/equipment/), [Reagents and standards](/laboratory/reagents/) and [Stability pulls](/stability/pulls/): the records behind each reminder.
- [Proficiency testing](/catalog/proficiency/): the participations behind these reminders.
- [Trend charts](/trends/): the charts behind the out-of-trend alerts.
- [Excursions](/monitoring/excursions/) and [Trend alerts](/monitoring/trend-alerts/): the monitoring excursions and trend alerts and their investigations.
- [Work list](/planning/) and [Workload](/planning/workload/).
