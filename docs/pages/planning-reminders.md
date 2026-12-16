---
title: Reminders
urls: planning:reminders
views: planning.views.reminders
templates: planning/reminders.html
models: laboratory.StockEntry, laboratory.StockItem, laboratory.ConsumableLot, validation.PeriodicReview, validation.ReviewFinding, monitoring.Schedule, monitoring.Missed, trending.Limits, trending.EvaluationAlert, laboratory.GrowthPromotionCheck, monitoring.Reading, monitoring.Sample, monitoring.Covered, analytical.AnalyticalTest, catalog.ProficiencyParticipation, laboratory.Equipment, laboratory.Calibration, laboratory.ReagentLot, laboratory.Qualification, stability.Pull, stability.Study, suppliers.SupplierQualification, suppliers.Reconfirmation, stability.Protocol, stability.ProductionFacts, stability.NoProduction, stability.SummarySchedule, stability.StabilityReport, laboratory.InstrumentCheckPlan, laboratory.InstrumentCheck
reviewed: 2026-12-16
summary: Work due includes instrument checks, calibrations, pulls, reagent lots, stock to reorder, consumable expiry, qualifications, proficiency testing, monitoring samples and alerts, and periodic reviews for some roles.
---

## Common tasks

### See what falls due this month

1. Open the page: it lists what falls due in the next 30 days, earliest first, overdue items first.
2. Select a reminder to open the record or yearly line that needs attention.

### Look further ahead or at one kind

1. Choose [[Within]] ([[Today]], or 7 to 90 days) or a [[Kind]] and select [[Apply]].

### Find yearly stability lines still short

1. Choose [[Yearly stability enrolment]] under [[Kind]] and select [[Apply]].
2. Select a reminder to check the lots for that year and packaging type.

### Find tests that must start soon

1. Choose [[Sample holding times]] under [[Kind]] and select [[Apply]].
2. Select a row to open the test, where an analyst selects [[Record testing started]] once it starts.

## Good to know

- Nothing is sent: open this page or the dashboard to see reminders. A sample holding time stays listed until testing starts, even after it ended.
- Overdue calibrations, pulls and proficiency testing rounds stay listed until resolved, as does an out-of-trend alert until an evaluation covers it. Expired lots get a notice.
- A pull counts once its window opens within the days shown. Low stock and Stock to reorder are dated today. A consumable lot is listed until its expiry date, then drops off: find it on Consumables.
- Periodic review reminders (the next review of each kind and open review findings) show only to quality, auditor and admin; the Kind filter offers them only to those roles.
- A qualification is listed only until an approved renewal for the same person or instrument, activity and work takes over, so renewing it removes the reminder.

## Purpose

A dated list of work including instrument checks and calibrations of equipment in service, scheduled pulls of active stability studies and released reagent and standard lots reaching their last day of use, approved qualifications reaching their last valid day, proficiency testing results due to a provider, samples that monitoring schedules make due, and out-of-trend alerts, of release results, stability results or media performance, that no evaluation covers yet, monitoring excursions and monitoring trend alerts that no investigation covers yet and scheduled monitoring samples missed with no reason recorded, lots low in stock, stock items to reorder, consumable lots reaching their expiry date, and, for people who read periodic reviews, the next periodic review of each kind and the open findings of reviews, so they can be planned before they block work.

## Who can use it

- Sign-in required. The roles **analyst**, **reviewer**, **quality**, **admin** and **auditor** can open it; other accounts receive 403. The page changes nothing.
- Reminders of kind Periodic review are listed only for **quality**, **auditor** and **admin**; other roles do not see them, and the **Kind** filter does not offer "Periodic reviews" to them.

## Layout

- **Section tabs** (Work list, Workload, Reminders, Figures, Reviewed tests and Lots and investigations (for reviewers, quality, auditors and administrators), Targets and thresholds), title, today's date and the introduction, which names the last day shown.
- A red notice when released reagent or standard lots that are not used up are already past their last day of use, with **Open the lots past expiry** (shown for All reminders and Reagents and standards).
- The toolbar: **Within** (Today, 7 to 90 days) and **Kind**, **Apply**, and **Clear all** when a filter differs from the default.
- The table: **Reminder** (the equipment, pull, yearly stability line, lot, low-stock lot, qualification, participation, alert, sample or schedule, with a detail line), **Date**, **Kind**, **Status**. Empty: "Nothing falls due in this window", with the explanation that nothing falls due in the days shown, no alert, excursion or missed sample waits, "and no periodic review or review finding falls due" (said to everyone, though only quality, auditor and admin see those reminders).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| A reminder | Always | Any reader | Opens the equipment record, the stability pull, the yearly enrolment line, the stability protocol or the summary awaiting signature, the reagent lot, the qualification, the proficiency testing participation, the trend chart, the monitoring sample or the sampling schedule |
| **Open the lots past expiry** | Released lots are past expiry | Any reader | Opens Reagents and standards filtered to Released but expired |
| **Apply** / **Clear all** | Always / a filter is set | Any reader | Changes the window or kind / returns to 30 days, all kinds |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Within | — | Today, 7, 14, 30, 60 or 90 days | No | How far ahead to look; default 30 days. "Today" shows what is due today or overdue |
| Kind | — | Choice | No | All reminders, Instrument checks, Calibrations, Stability pulls; Yearly stability enrolment; Stability summaries; Reagents and standards; Qualifications; Supplier reconfirmation; Proficiency testing; Sample holding times; Out-of-trend alerts; Monitoring excursions; Monitoring trend alerts; Monitoring samples; Periodic reviews (only offered to quality, auditor and admin); Low stock; Stock to reorder; Consumables |
| Date | `InstrumentCheckPlan.interval_days`, `Calibration.due_date`, `Pull.due_date`, `ReagentLot.last_use_on`, `Qualification.valid_until`, `ProficiencyParticipation.results_due` | Date | — | For yearly enrolment, today or the last day of a previous manufacture year. Instrument check due, calibration valid until, the pull's due date, the lot's last day of use, the qualification's last valid day, the day proficiency testing results are due, the day a sample holding time ends, the day the review of an out-of-trend result was signed (for media performance, the day its check was recorded), the day a monitoring sample with an excursion or trend alert was taken, or the first day of a scheduled sample's period; the list is sorted by it |
| Status | — | Status | — | Yearly enrolment shows Due or Overdue. Calibration: "Overdue by N days", "Due today", "Due in N days". Pull: "Overdue: window closed …", "Due now, until …", "Window opens in N days". Lot: "Expires today", "Expires in N days". Qualification: "Last valid day today", "Expires in N days". Out-of-trend alert: "Not evaluated" (red). Monitoring excursion: "Not investigated" (red beyond an action limit, amber beyond an alert level). Monitoring trend alert: "Not investigated" (amber). Monitoring sample: "Missed, no reason recorded" (red), "Due today" or "Due now, until DATE" (amber), "Due from DATE" (neutral). Periodic review and review finding: "Overdue by N days" (red), "Due today" (amber), "Due in N days" (amber within 7 days, otherwise neutral); "In progress: PR-n" (neutral) when a review of that kind is open. Low stock: "Low in stock" (amber). Stock to reorder: "Reorder" (amber). Consumable: "Expires today" or "Expires in N days" (amber within 7 days, otherwise neutral) |
| Supplier reconfirmation | `SupplierQualification.every_months`, `Reconfirmation.signed_at` | Date and link | — | Month anniversary, supplier, qualification, material and tests to compare |

## Rules and hidden logic

- **Supplier reconfirmation** appears on the local day the approved month interval elapses, even if no lot arrives that day. The look-ahead window never shows it early. Open the qualification to see the current count and lot due.
- The first anniversary runs from the first day covered, or confirmation of the last required initial lot. Later anniversaries run from the local day of confirmation. A shorter month uses its last day. Dates beyond the qualification's last day, revoked qualifications and lot-only intervals produce no reminder.

- **Stability summaries** (kind "Stability summary review"): each protocol code with a summary review interval whose next summary is due by the last day shown, overdue ones included. Due on the day reviews started while no summary is signed, then the interval after the latest signed summary, never before the day reviews started. The row reads "Summary of <protocol code>" with "<product> · after SR-n signed <date>" (or "no summary signed yet") and opens the protocol. Status: "Overdue by N days" (red), "Due today" (amber), "Due in N days". While a summary awaits signature the status adds "· SR-n awaits signature" with the same colour, and the row then opens that summary. The row stays until a summary is signed or quality clears the interval, also after every study of the protocol code has closed.
- Yearly stability enrolment includes each short line with eligible lots. This year's short lines are dated today. Prior years use their final local day. A line without eligible lots stays on Stability. Additional studies do not clear a reminder. Late starts can clear a reminder for an earlier year. A corrected manufacture date or year after a study began can bring the reminder back.
- The laboratory chooses how dates and day counts appear. The window still ends on the day shown. Times, results and stock quantities keep the format of the source record.
- **Instrument checks** lists instruments in service with an approved check due today or overdue. It includes checks that allow use while overdue. Each row opens the equipment record. The first check falls due on approval, then on the day of a pass plus the interval. A longer window still shows only checks due now.
- Calibrations: equipment in service whose latest counting calibration passed and was accepted, valid until today plus the window or earlier (overdue included).
- Stability pulls: scheduled pulls of active studies whose window (due date ± the time point's window days) opens by the last day shown, including pulls due now and overdue ones, as on the Stability pulls list.
- Reagents and standards: released lots, not used up, whose last day of use (the expiry date, or the end of the in-use period when that is earlier) is from today to the last day shown. Lots already past it are counted in the notice only; used-up lots are in neither.
- Qualifications: approved qualifications of people and of instruments that are in effect today and whose last valid day is from today to the last day shown. The row reads "QUAL-n · activity" with the person (or the asset ID), "performing the work", "reviewing results" or "intended use", and the last valid day. Revoked, expired and not-yet-started qualifications are not listed, nor those of an inactive account or of equipment out of service. One is also left out when an approved qualification of the same person or instrument, for the same activity (any case) and the same work, starts by the day after its last valid day and runs past it. The status is amber within 7 days.
- Proficiency testing: open participations whose day results were reported is not recorded yet and whose results due day is on or before the last day shown, with no earlier limit, so overdue ones stay. The row reads "PT-n · method code" with "<provider>, <round>: results due <date>"; the date column is the results due day. Status: "Overdue by N days" (red), "Due today" (amber), "Due in N days" (amber within 7 days, otherwise neutral). Participations with a report, under review, in follow-up, closed or cancelled are not listed.
- Out-of-trend alerts: results that conform to their specification, broke a rule of the trend chart's limits or rules in force when their review was signed, and are covered by no evaluation. They are listed whatever the window, with no earlier limit. The row reads "TC-n · T-n" with "<test name> of <material code>, lot <lot number>: <value> <unit>. <rules broken>"; for a stability result it reads "<test name> at <storage condition> of <protocol code>, study <study> at <time point>: <value> <unit>. <rules broken>", the rules with their figures. For media performance (a result that passed its check's criterion and broke a rule of the limits in force when its check was recorded) it reads "TC-n · LOT-ID" with "<quantity> of <organism strain> on <medium>, lot <LOT-ID> read YYYY-MM-DD: <value> <unit>. <rules broken>" (no unit for a productivity ratio). The date column is the day the review was signed, or the day the check was recorded. Status: "Not evaluated" (red). The row opens the chart. An alert leaves the list once an evaluation covers it, even while that evaluation is open.
- Monitoring excursions: current readings of monitoring samples beyond an alert level or an action limit that no investigation covers, listed whatever the window, with no earlier limit. The row reads "POINT-CODE · MS-n" with "<parameter> at <area>: <reading> <unit>, beyond the action limit" (or "alert level"); the date column is the day the sample was taken, and the row opens the sample. An excursion leaves the list once an investigation covers it, even while that investigation is open.
- Monitoring trend alerts: readings of monitoring samples that completed the pattern of a trend rule of their limits version and that no investigation covers, listed whatever the window, with no earlier limit. The row reads "POINT-CODE · MS-n" with "<parameter> at <area>: <reading> <unit>. <what the rules found>."; the date column is the day the sample was taken, and the row opens the sample. Status: "Not investigated" (amber). An alert leaves the list once an investigation covers it, even while that investigation is open.
- Monitoring samples: for each sampling schedule in use, its next sample: the period under way while no sample of the point in the schedule's state has met it, or the next period when it starts by the last day shown. Also listed, whatever the window and even for an ended schedule, each period that ended with no sample and no reason recorded. The row reads "POINT-CODE · SCH-n" with "<frequency>, <state>, at <area>: one sample in <period>" ("no sample in <period>" when missed); the date column is the period's first day and the row opens the schedule. "Due now, until DATE" names the period's last day. Once a reason is recorded, the missed period leaves the list.
- Periodic reviews (quality, auditor and admin only): for each kind (access, audit trail, system), the next review after the latest concluded one, when its next due date is on or before the last day shown, overdue included. The row reads "<Kind> review" with "Next <kind> review after PR-n (<period>), due <date>"; the date column is the next due date. When a review of that kind was opened after that conclusion and is still open, the status reads "In progress: PR-n" and the row opens it; otherwise it opens the concluded review. A kind never concluded has no reminder. Also each open finding of a review not cancelled whose due date is on or before the last day shown (no earlier limit), "Finding PR-n/m" with "<kind> review: <what was found, cut at 120 characters>", opening the review. A finding leaves the list when closed or withdrawn.
- Sample holding times: open tests whose frozen method version states a holding time, on which no start, replicate or plate set is recorded, when the time ends by the last day shown or has ended (no earlier limit). Tests a supplier's result stands in for are left out. The row reads "T-n · test code" with "<Material>: start testing within <time> of sampling (sampled <when>, or pulled or sampled on a day), by <date time>"; the date column is the day the holding time ends. Status: "Start by DATE TIME" (amber within 24 hours, otherwise neutral) or "Holding time ended N ago" (red). The row opens the test.
- Low stock: lots neither rejected nor used up whose latest stock balance is at or below their stock reminder level, listed whatever the window and dated today. The row reads "IDENTIFIER · NAME" with "Reagent, lot NUMBER: 12.5 mL left, reminder at 50 mL" (kind, quantity left and level, in the stock's unit), status "Low in stock" (amber), and opens the lot. A lot with no level, or whose stock is not counted, is not listed. The Kind filter shows them alone as "Low stock".
- Stock to reorder: stock items with a reorder level whose stock across their lots is at or below it, listed whatever the window and dated today. Stock adds up the released lots and the lots awaiting release, neither used up nor past their last day of use, in the item's unit; lots not counted, past their last day or counted in a unit of another kind are left out. The row reads "CODE · NAME" with "Reagent: 0.45 L (0.2 L released, 0.25 L awaiting release) in stock, reorder at 1 L", followed by "; lots not added: …" (for example "1 not counted") when lots in use were left out, status "Reorder" (amber), and opens the stock item. An item with no level is not listed. The Kind filter shows them alone as "Stock to reorder".
- Consumables: consumable lots not used up whose expiry date falls from today to the last day shown, soonest first; a lot already past its expiry date is not listed (the Consumables list's expiry filter shows those), and a lot with no expiry date is never listed. The row reads "IDENTIFIER · NAME" with "Consumable, supplier lot X, expiry date DATE" (supplier lot only when it has one), the date column is the expiry date and the row opens the lot. The Kind filter shows them alone as "Consumables".
- Dates are calendar days in the deployment time zone. Twenty-five rows per page by default.
- Not enforced by this page: no message, e-mail or task is created, and nothing here stops work; the result pages check equipment, calibration and lots when they are used.

## Related pages

- [Stability and retention](/stability/) shows the same yearly count and the lines already complete.
- [Equipment](/laboratory/equipment/), [Reagents and standards](/laboratory/reagents/), [Stock items](/laboratory/stock-items/), [Consumables](/laboratory/consumables/) and [Stability pulls](/stability/pulls/): the records behind each reminder.
- [Proficiency testing](/catalog/proficiency/): the participations behind these reminders.
- [Trend charts](/trends/): the charts behind the out-of-trend alerts.
- [Excursions](/monitoring/excursions/) and [Trend alerts](/monitoring/trend-alerts/): the monitoring excursions and trend alerts and their investigations.
- [Periodic reviews](/validation/reviews/): the reviews and findings behind the periodic review reminders.
- [Work list](/planning/) and [Workload](/planning/workload/).
- Supplier qualification record.
