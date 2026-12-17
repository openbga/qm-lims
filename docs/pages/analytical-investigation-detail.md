---
title: Investigation record
urls: analytical:investigation_detail
views: analytical.views.investigation_detail
templates: analytical/investigation_detail.html, includes/signature_list.html, includes/history_panel.html, analytical/_investigation_status.html, analytical/_test_status.html
models: analytical.Investigation, analytical.InvestigationEntry, analytical.AnalyticalTest, core.ElectronicSignature, core.AuditEvent, nonconformances.LabOpsRequest, nonconformances.LabOpsStatus
reviewed: 2026-12-16
summary: One out-of-specification investigation: the original result and any retests, the written record, and quality's signed conclusion. Its lot, pull or reassessment stays held while it is open.
---

## Common tasks
### Record the laboratory assessment
1. Select [[Record entry]] and choose the entry type on that page. Analysts, reviewers and quality can add entries while it is open.
### Escalate to a full investigation
1. As a reviewer or quality, select [[Escalate investigation]]. It shows only in Phase I.
### Authorize a retest or resample
1. As quality, select [[Authorize retest]] and sign with your PIN on that page.
2. The linked test appears under [[Results and lineage]], ready to record.
### Record the nonconformance
1. As a reviewer or quality, select [[Record nonconformance]] in the Nonconformance panel. Use [[Correct nonconformance]] once one is recorded.
2. Enter the reference by hand or select [[Request Lab Ops nonconformance]] when offered. A confirmed result needs one or the reason none is needed.
3. For a delivered request, read [[Lab Ops status]] with its check time. Select the returned number to check the work in Lab Ops.
### Conclude the investigation
1. As quality, select [[Conclude]], choose the outcome and sign with your PIN on that page.
## Good to know
- Retests never replace the original result unless the conclusion documents an assignable cause. Averaging or discarding the original is not supported.
- A laboratory assessment entry is needed before a retest is authorized or a conclusion is signed.
- Quality cannot conclude if they opened it, wrote its entries or generated its test data. Escalation and retest authorizations do not count.
- Retests used counts the linked tests that were not invalidated, against the specification's allowance.
- A stability pull, reassessment or additional testing investigation holds just that work. The lot's record is not changed.

## Purpose

One out-of-specification investigation: phase, lineage of the original result and any retests, the written record, and quality's signed conclusion.

## Who can use it

- Sign-in required. Viewing requires **analyst**, **reviewer**, **quality**, **admin** or **auditor**; others receive 403.
- **Record entry**: analyst, reviewer or quality while open.
- **Escalate investigation**: reviewer or quality while in Phase I.
- **Record nonconformance** and **Correct nonconformance**: reviewer or quality while open. Analysts, auditors and an account holding only Admin do not see them and the page refuses them.
- **Authorize retest**, **Conclude**: quality while open, each only when its signing page would accept it; otherwise the header says why in its place. For quality, **Conclude** is the primary button, and **Record entry** sits under **More** (after Escalate investigation and Authorize retest): recording an entry makes you an investigator, who cannot conclude. For analysts and reviewers **Record entry** is the primary button.
- **Admin** alone is a read role: no entry, escalation, authorization or conclusion buttons. Admin together with a lab role gets that role's buttons and its independence rules.

## Layout

- For a test belonging to AT-n the header links to that record. **Additional testing held** shows the trigger and explains the effect of a confirmed failure.

- **Header**: "INV-n out-of-specification investigation"; status, Lot link (for a stability test: "Stability pull <pull> · lot <number>", the pull linking to the pull record; for a reassessment test: "Reassessment RA-n · lot <number>", linking to the reassessment record), Opened, Revision; action buttons.
- **Open**: alert "Lot held" with the trigger. For a stability test the alert is "Pull held": the trigger, "Stability pull <pull> cannot be accepted until quality signs a conclusion.", the retest rule, and that the record of the lot is not changed by the investigation (whether the lot needs a hold or other action is for quality to decide). For a reassessment test the alert is "Reassessment held": the trigger, "Reassessment RA-n cannot be concluded until quality signs a conclusion of this investigation.", the retest rule, "A confirmed failure is concluded on the reassessment as the end of the lot's use." and that the record of the lot is not changed by the investigation. For a cleaning sample's test the alert is "Verification held": the trigger, "Cleaning verification CV-n cannot be concluded until quality signs a conclusion of this investigation.", the retest rule and "Cleaning again starts a new verification, and this one stays on the record." A cleaning sample's test is retested on the same sample, never resampled. **Closed**: **Conclusion** card (Outcome, Assignable cause, Conclusion, Closed).
- **Nonconformance** panel (between the header cards and Results and lineage), with **Record nonconformance** or **Correct nonconformance** in its header while you may use it. With a reference recorded: Quality system, Number (a link when a link was given), Recorded (person, time and where: from the record, at the escalation or at the conclusion), Corrected (person, time and revision, only after a correction) and, once closed, Conclusion "Kept by the signed conclusion". Closed without one: Nonconformance "None needed, as signed with the conclusion" and Reason. Otherwise "No nonconformance is recorded. A confirmed result is concluded with its nonconformance, or with the reason none is needed." while open, or "No nonconformance was recorded." once closed. With a Lab Ops request: Quality system "OpenBGA Lab Ops", Lab Ops request (the returned number as a link, or the waiting or stopped status with its reason), Requested by and, once closed, what the conclusion kept. With a cancelled request and no reference: Lab Ops request "Cancelled", Cancelled (person and time) and Reason.
- **Results and lineage** ("N of M retests used"): Test, Kind, Sample (the stability pull for a stability test), Replicates, Reportable, Status (as on Testing and investigations, including "Reviewed · conditional pass" for a conditional pass). First row is "Original result".
- **Investigation record**: dated entries; empty "No laboratory assessment yet".
- **Electronic signatures** (count): one line per signature with signer, meaning, server time, the record revision it binds and the start of the content hash. **History**: the attributed audit events, oldest first.
- Opening, conclusion, nonconformance entries, signatures, history and **Viewed** use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record entry** | Investigation open | Analyst, reviewer, quality | Opens the entry form |
| **Escalate investigation** | Phase I open | Reviewer, quality | Opens the escalation form |
| **Record nonconformance** / **Correct nonconformance** (panel header) | Open; recorded or not | Reviewer, quality | Opens the form to record, or correct with a reason, the investigation's nonconformance |
| **Authorize retest** | Open, and authorizing would be accepted (the assessment is recorded, the allowance is not used up, you are not an author of the result, the lot, pull or reassessment still takes testing) | Quality | Opens the signing page. Otherwise the header shows the reason instead, for example "The approved specification allows no further retests or resamples." |
| **Conclude** | Open, and concluding would be accepted (the same checks as its signing page) | Quality | Opens the signing page; it is quality's primary action. Otherwise the header shows the reason instead, for example "Record the laboratory assessment first." |
| Lab Ops number | Delivered request | Any reader | Opens the nonconformance in Lab Ops, which checks access separately |
| **Cancel Lab Ops request** | Open with an undelivered request | Quality | Opens the form to cancel delivery with a reason |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Status | `Investigation.phase`, `outcome` | Text | — | Phase I open · lot held, Phase II open · lot held ("pull held" instead of "lot held" for a stability test, “reassessment held” or “additional testing held” for work after release, "verification held" for a cleaning sample's test), Closed · OOS confirmed, Closed · original invalidated |
| Trigger | `Investigation.trigger` | Text, max 200 | — | Why it opened, worded for the result type: "Out-of-specification CODE: reportable 0.10 %"; for a less-than result "…: <2000 CFU/g cannot be shown to meet at most 1000 CFU/g"; for a qualitative result "…: observed Present, expected Absent". Longer text is shortened with "…" |
| Replicates | `Observation.value_text`, `observed_text` | Text as recorded, separated by "; ", with unit | — | Current readings of each test; qualitative readings show what was observed in brackets |
| Reportable | `AnalyticalTest.reportable_text` | Text | — | As frozen at submission, e.g. "99.8", "<10" or "Present"; "—" before |
| Outcome | `Investigation.outcome` | Text | — | "Original result invalidated: assignable cause" or "Out-of-specification result confirmed" |
| Assignable cause | `Investigation.assignable_cause` | Text | — | Shown only when recorded |
| Retests used | `AnalyticalTest.investigation` | Count | — | Linked tests not Invalidated, against the specification's retest allowance. A linked test recorded as not completed before it held any observation (corrected ones included) or raw-data file is not counted; one that held any is |
| Lab Ops status | `LabOpsStatus.status`, `checked_at`, `attempted_at` | Label, date and time | — | Open, Investigating, Corrective action, Verification or Closed with the last successful check time |
| Nonconformance | `Nonconformance.system`, `number`, `link` | Text and link | — | The quality system and number of the nonconformance the investigation raised, with its link when given; at most one |
| Kept by the conclusion | `Investigation.nonconformance` | Text | — | The copy the signed conclusion keeps: the reference, or the reason none is needed |
| Entry type | `InvestigationEntry.kind` | Text | — | Laboratory assessment, Hypothesis or test plan, Evidence, Escalation, Authorized retest or resample, Impact on other lots or products |

## Rules and hidden logic

- An investigation on AT-n prevents signing the comparison. Any authorised retest uses the same sample. A confirmed failure requires a signed difference with an impact assessment or the reason none is needed. This investigation never changes the lot's signed release or its dates.

- After a receipt correction puts lot-size inspection on hold, existing evidence still needs investigation. Quality can conclude independently against the original requirements. A retest or resample stays blocked.

- When an individual test fails, the trigger names its container so you can trace the result to the original sample. The investigation holds the lot until resolved under the normal rules.
- A marked test answers for its original container only. A repeat uses that sample or an eligible replacement linked to the same container, subject to the usual authorization. A composite result remains supplementary across repeats.

- **Reassessment hold**: an investigation of a reassessment test holds the reassessment (it cannot be concluded as suitable while the investigation is open, and cannot be withdrawn) and never the lot; it has no lot. Only a retest of the sample taken for the reassessment can be authorized, never a resample, and once the reassessment is concluded or withdrawn its tests take no more work, so Authorize retest and Conclude are then refused.
- **Pull hold**: an investigation of a stability test holds the pull (it cannot be accepted) and never the lot; it has no lot. Only a retest of the material that was pulled can be authorized, and once the study is closed its pulls take no more testing, so Authorize retest and Conclude are then refused.
- **Lot hold**: while open, the lot cannot receive an approving QC disposition until quality signs a conclusion. Retests never replace the original result unless the conclusion documents an assignable cause; averaging or discarding the original is not supported.
- **Allowance**: retest or resample limit comes from the frozen specification (0 to 3). Linked tests invalidated by batch rejection, and retests or resamples recorded as not completed without any work held, do not use it.
- **Opened by a test not completed**: when quality records that a test cannot be completed while a reading is outside its limits, this investigation is opened on that test (its trigger reads "Out-of-limit CODE values X in a test that could not be completed"). The original test then shows Not completed and is never reviewed; the investigation can be concluded without that review. A retest or resample of an investigation recorded as not completed leaves the decision to the investigation, which stays open.
- **Nonconformance**: at most one, recorded or corrected only while the investigation is open, by a reviewer or quality, with an audit event (`nonconformance.recorded`, `nonconformance.corrected`). Each change raises the investigation revision, so a conclusion page opened before is refused as stale. The signed conclusion keeps a copy, and once closed the reference cannot change (service and database). The history lists these events. It sits beside an entry's "Controlled reference", which is unchanged.
- **Records are append-only**: entries and history cannot be edited. Each change raises the investigation revision.
- Not enforced by this page: any time limit for phases, or Phase II before a retest.
- **Lab Ops request**: the record shows the waiting status or delivery refusal, or the returned number and link. Delivery attempts appear in History. Quality can select **Cancel Lab Ops request** on an open record while delivery is incomplete. The record identifies a waiting request kept by a signature if delivery finishes later.
- **Delivery stopped**: when Lab Ops refuses a request for good the record shows "Lab Ops delivery stopped." with the reason. That request does not count at the conclusion. Quality cancels it, then a reference is entered by hand.
- **Cancelled request**: until a reference is entered by hand, the Nonconformance panel shows Lab Ops request "Cancelled", Cancelled (person and time) and Reason, above "No nonconformance is recorded. …" while the investigation is open. It stays in History afterwards. A cancelled request does not count at the conclusion, and a new request cannot be made for the same record.
- **Lab Ops status** appears for a delivered request while its connection is configured. Before a successful check it says “Awaiting first check” or “No successful check yet”. A later failure leaves the last status and time visible with “Latest check failed”.
- The scheduled check leaves the record revision, signed conclusion, lot export and product review unchanged. Status changes, failures and recovery are audited separately from this record's history.

## Related pages

- [Investigations](/testing/investigations/)
- Lot testing page, Test record.
- Record entry, Escalate, Authorize retest, Conclude.
- Record or correct the nonconformance of an investigation.
