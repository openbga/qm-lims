---
title: Study record
urls: stability:study_detail
views: stability.views.study_detail
templates: ops/record.html
models: stability.Study, stability.ShelfLifeEvaluation, stability.StabilityReport, stability.Pull, analytical.AnalyticalTest, core.ElectronicSignature, stability.Protocol
reviewed: 2026-12-16
summary: One stability study: its lot, protocol, next pull, the pull schedule by condition and time point, and the reviewed results so far. Quality users close the study here.
---

## Common tasks
### Find the next pull to take
1. Read [[Next pull]] in [[Details]] for the earliest scheduled pull and its status.
2. In [[Pull schedule]], select a cell to open that pull.
### Record a pull or mark it missed
1. In [[Pulls]], select [[Record pull]] in the [[Next]] column. Analysts see it while the pull is scheduled.
2. A quality user without the analyst role sees [[Mark missed]] there once the pull's window has closed.
### Compare results over time
1. Scroll to the Results section of a storage condition. Each row is a time point and each column a test with its acceptance criterion.
2. To report them with a conclusion, select [[Write report]] under More. Quality users see it; another quality person signs the report.
### Evaluate the shelf life or follow a trend
1. Select [[Evaluate shelf life]] under More. Quality users see it when the study's protocol names a specification.
2. Read [[Shelf-life evaluations]] to see the evaluations that use this study.
3. Select [[Trend chart]] under More to follow a test at one condition. [[Trend charts]] lists the charts and any open alerts.
### Close the study
1. Select [[Close study]]. It shows to quality users who did not start the study, while it is active.
2. Choose completed or terminated and sign with your PIN on that page.
3. Select [[Write final report]] to report the closed study. Closing does not need one.
## Good to know
- A stability result never changes the lot's record. [[Criteria not met]] leaves any hold to quality. [[Out-of-trend alerts]] lists results that broke a trend rule; [[Criteria not met]] replaces it.
- Accepted does not mean conforming. An accepted pull tested in the system reads "Accepted · meets acceptance criteria" or "Accepted · acceptance criteria not met".
- Each result is judged against the criterion frozen on its test, which can differ from the protocol's current one.
- The person who started the study cannot close it, even with the quality role.
- Shelf-life evaluations and trend charts can use this study only when its protocol names a specification. Otherwise their sections and actions are hidden.

## Purpose

A study's lot, protocol and every scheduled pull with its timing status; where a study is closed.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- Action buttons are shown only to roles that can use them; the server checks again.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action buttons, and the server refuses every action (403). Admin plus a laboratory role keeps that role's actions; independence rules (no self-review) apply to everyone.

## Layout

- **Header**: breadcrumbs (Studies, this study), title (protocol product and lot number), identifier, state label (Active, Completed, Terminated) and action buttons. The status is the filled label; the identifier is a code; a muted line under it gives "Time zero" and "Record revision". One primary button, the next step for you; further buttons are secondary or under **More**.
- **Details**: the facts below, starting with **Next pull**: the earliest scheduled pull: when it is overdue or due now, its status label in its tone (Overdue red, Due now amber) with the time point and due date under it; otherwise the time point and due date followed by Upcoming; blank when no pull is scheduled.
- **Pull schedule** (when the study has pulls): one row per storage condition (label and setpoint), one column per time point (label and planned date); each cell is that pull's status label in its tone (Overdue red, Due now amber, Upcoming grey, Awaiting acceptance, Accepted) and links to the pull, "—" where the condition has no pull at that time point.
- **Pulls**: timepoint (links to the pull), due date, window, status (Upcoming, Due now, Overdue, Awaiting acceptance, Accepted, Missed; an accepted pull tested in the system reads "Accepted · meets acceptance criteria" or "Accepted · acceptance criteria not met"), tests, pulled by and a next-step link (**Record pull** or **Mark missed**).
- **Notice** "Criteria not met" (danger), when a pull of the study was accepted with the outcome "does not meet": it lists the time points and says the record of the lot is not changed by a stability result and that any hold or other action is for quality to decide.
- **Results · <condition>** (one for each storage condition that has a pull tested in the system): rows are the condition's time points by interval, each linking to its pull; columns are the tests, each headed "<name> (<code>): <acceptance criterion>". A cell shows the reviewed result with unit (green), "<result> · out of specification" (red), "<result> · open" or "In testing" while undecided, "Fails · test not completed" (red) when a pull's failure was confirmed by an investigation, no result is reported and a test of that time point was recorded as not completed, "Not judged · assay failed" for a test judged by mass variation without a result whose assay at that time point failed (it neither blocks nor decides the pull), and for a time point without tests "Missed", "Not pulled yet", "Sample <reference>, tested with the lot", "External evidence" or "No test assigned". Where the criterion changed between time points, the heading names the test only and each result adds "(against <criterion>)". Time points are rows so that the table grows down the page and a phone shows every result. Empty: "No results yet."
- **Shelf-life evaluations** (only when the protocol names a specification): Evaluation (identifier and test name, links to the record), Storage condition and State, newest first. Empty: "No evaluation uses this study yet."
- **Reports**: the reports of this study and the protocol summaries that hold it: Report (SR-n link with its kind), State, Written by and Written, newest first. Empty: "No report holds this study yet."
- **Trend charts** (only when the protocol names a specification): Chart (TC-n link with the test name), Storage condition, Test and This study ("N open alerts" red, "No approved rules" neutral or "No open alert" green). The charts are those of every study of this protocol in this container closure. Empty: "No trend chart follows the studies of this protocol in this container closure yet."
- **Notice** "Out-of-trend alerts" (amber), when no "Criteria not met" notice shows and results of this study have open alerts: it lists each as test, test code at time point (result and unit) on the chart, and says quality evaluates them and that a stability result changes no lot's record.
- **Signatures**: signer, meaning, server time, record and bound revision, content hash prefix; a short "No signatures yet." line when there are none.
- **History**: audit events in order with changes, reasons and actors; "No history recorded."
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Close study** | Study Active, you are Quality, you did not start the study, and no testing of its pulls is in progress (otherwise the header says "Testing of the study's pulls is in progress; finish it first: …") | Quality | Opens the signing page. It is the primary button only once no pull is still scheduled; until then it is a secondary button |
| **Evaluate shelf life** (More) | You are Quality and the study's protocol names a specification | Quality | Opens the new evaluation form with this study chosen |
| **Write report** (More) / **Write final report** | You are Quality. Write report while the study is Active (under More); Write final report once it is closed | Quality | Opens the new report form for this study |
| **Trend chart** (More) | You are Quality and the study's protocol names a specification | Quality | Opens the New trend chart of stability results form for this study |
| **Record pull** (header) | The study is Active, a pull is scheduled and you are an Analyst | Analyst | The primary button: opens the form for the earliest scheduled pull |
| **Record pull** (Next column) | Pull Scheduled, study Active and you are an Analyst | Analyst | Opens the form. Where nothing is open to you, the column names the next step ("Record pull", "Accept pull") in muted text |
| **Mark missed** (Next column) | Pull Scheduled, today is after its window, and you are Analyst or Quality | Analyst, Quality | Opens the reason form |

Only one link shows in a pull row: Record pull takes precedence for Analysts. The server checks study and pull state and roles again.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Lot / Protocol | `Study.lot`, `Study.protocol` | Links | — | What is under study (lot number, protocol identifier) |
| Primary packaging / Additional study | `Study.packaging`, `Study.additional_reason` | Type and reason | When applicable | Type on the approved yearly programme and any reason for starting an additional study |
| Container and closure, Time zero | `Study.*` | Text, date | — | Study design |
| Lot rule basis at start | `Study.rule_basis` | Text | — | Rule set code, version and revision at the start |
| Started by | `Study.created_by` | User | — | Cannot close the study |
| Closed | `Study.closed_at` | Time | — | Time of closure; shown only once the study is closed |
| Revision | `Study.revision` | Integer | — | Raised by each change |
| Pulls table | `Pull.*`, `ProtocolTimepoint.*` | Rows | — | Timepoint (condition and label, links to the pull), Due, Window (from to to), Status, Tests (codes), Pulled by, Next. Empty: "No pulls scheduled." |

## Rules and hidden logic

- For a yearly programme the packaging and any additional-study reason are frozen at the start. Open the protocol to see whether the study counts under the latest production facts. Additional studies never count. A late start retains its actual time zero.
- Time zero, the next pull, the schedule and each pull window share the laboratory’s date format. The choice leaves all due dates and windows unchanged.
- Windows are the due date plus or minus the timepoint's window days. Status is Upcoming, Due now or Overdue while Scheduled (by today's local date), then Awaiting acceptance (pulled), Accepted or Missed; the labels match the pull list's Status filter.
- A terminated study's pulls that were not taken or not accepted take no more work: they read "Terminated" and never count as Overdue, Due now, Upcoming or Awaiting acceptance. **Mark missed** is offered only when marking it missed would be accepted (an active study, the window closed).
- Pulls are listed by due date, then identifier.
- **Out-of-trend alerts**: worked out from the record each time the page opens (results that conform to their specification, broke a rule of the approved rules in force when their review was signed, and are covered by no evaluation). The notice shows only when there is no "Criteria not met" notice.
- The Results sections read only pulls with tests of their own; they judge each result against the criterion frozen on its test, not the protocol's current one.
- **Close study** is refused while testing of the study's pulls is in progress (see Close study). Once a study is closed its pulls take no more testing.
- A closed study and its pulls are immutable.
- A report freezes the record when it is written; the Reports section lists it whatever its state. Writing or signing a report changes nothing on the study.

## Related pages

- [Stability studies](/stability/studies/)
- Protocol record, Lot record (from the links)
- Close study (signing page)
- New stability report, Stability report (from the Reports section)
- New trend chart of stability results, Chart record (from the Trend charts section)
- [Stability pulls](/stability/pulls/)
