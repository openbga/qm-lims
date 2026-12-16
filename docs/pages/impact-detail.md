---
title: Impact assessment record
urls: impact:detail
views: impact.views.assessment_detail
templates: ops/record.html
models: impact.Assessment, impact.Item, stability.StorageExcursion, stability.Hold, core.ElectronicSignature, core.AuditEvent, nonconformances.LabOpsRequest, nonconformances.LabOpsStatus
reviewed: 2026-12-15
summary: One impact assessment: the problem, the records it names (tests, lots, studies, certificates) with the decision on each, holds placed, and the conclusion. Quality decides and concludes; others read.
---

## Common tasks

### Decide on each record

1. Select [[Record decision]] in the row. Use [[Change decision]] to revise it while the assessment is open.
2. Choose Affected or Not affected, give the reason, and for Affected say what is done about it.

### Protect an affected lot

1. In the Lots table, select [[Place hold]] in the lot's row and give the reason.
2. Release the hold later on its own page.

### Conclude the assessment

1. When every record has a decision and nothing new is found, select [[Conclude]]. Another quality person who took no part in it does this.
2. Sign with your PIN on that page.

### Record the nonconformance

1. Select [[Record nonconformance]]. Once one is recorded, the action is [[Correct nonconformance]] under More.
2. Enter the system and number. On a connected deployment, you can instead select [[Request Lab Ops nonconformance]].
3. If a record is affected, the conclusion needs a reference, a waiting request or a reason none is needed. After delivery, check [[Lab Ops status]] and its time beside the returned number.
4. Before withdrawing an assessment started in error, use [[Cancel Lab Ops request]] under [[More]] if delivery is still outstanding.

### Add records the system did not find

1. Select [[Add record]], choose the kind and name the record.
2. If the page says new records are found, select [[Find affected records]] first.

## Good to know

- The assessment changes none of the records it names. Tests, lots, studies and certificates are acted on through their own pages and signatures.
- A certificate is withdrawn on the certificate's own page, with a signature and the evidence that recipients were notified. Marking it Affected here does not withdraw it.
- Conclude shows only when every record has a decision and no new record is found from the cause.
- You cannot conclude an assessment you started, decided or held part of, or whose assessed work you did.
- Concluded and Withdrawn are final. Earlier decisions stay in the audit trail.

## Purpose

The record of an impact assessment: what failed, the period of concern, every record the problem may have affected, quality's decision on each, any protective holds and the signed conclusion.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; others receive 403.
- **Record nonconformance** and **Correct nonconformance** show to quality users while the assessment is Open; the page is quality only.
- **Find affected records**, **Add record**, **Record decision**, **Change decision**, **Place hold**, **Conclude** and **Withdraw** show to quality users while the assessment is Open. The server checks the role again on each page.
- A quality user who started the assessment, added or decided one of its records, placed one of its holds, used the failed resource in the period or produced or investigated the work it assesses sees "You took part in this assessment or in the work it assesses: another quality person concludes it." in place of **Conclude**.
- Admin alone is read-only here.

## Layout

- **Header**: breadcrumbs (Impact assessments, IA-n), the title "IA-n · <problem>", the status (Open, Concluded or Withdrawn) and the action buttons.
- **Notice** (when one applies): "New records found" with the number of records the cause now finds that are not yet in the assessment; "Decisions needed" with the number without a decision; "Concluded" with the counts affected and not affected and the reason; "Withdrawn" with the reason.
- **Facts**: Cause (for a storage excursion "Storage excursion · EXC-n · <location code> · <name>", for example), What happened, Date found, Period of concern, Quality-system reference ("None" when empty), Nonconformance (system and number, a link when a link was given, with who recorded it and where, who corrected it and "kept by the signed conclusion" once concluded; "None needed, as signed with the conclusion" with Why none is needed; a Lab Ops request as its returned number and link or its waiting or stopped status, with who requested it; "Lab Ops request cancelled" with who cancelled it and when, followed by Why the request was cancelled; or "None recorded"), Records (total and without a decision), Started by, Started, Decided, Reason for the decision. The revision shows in the line under the title.
- **Records**, one table per kind that has records, in the order Tests, Lots, Stability studies, Certificates. Columns: Record (link), Now (the record's current status, "out of specification" for a failing test), Why it is in the assessment (the basis and whether Found from the cause or Added by quality), Decision (Affected with its follow-up, Not affected with its reason, or "No decision"), Follow-up reference, and Decide. The Lots table also has Hold (identifier, link and state) and Protect. A note under Lots explains the hold; a note under Certificates says a certificate is withdrawn on its own page.
- When there are no records: "No record is in the assessment. Add the records it may have affected."
- **Signatures** and **History**: the conclusion or withdrawal signature and the audit events of the assessment and its records.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Find affected records** | Open, and the cause finds records not yet in it | Quality | Opens Find affected records |
| **Add record** | Open | Quality | Opens Add record |
| **Conclude** (primary) | Open, no record without a decision, nothing new found, you are not an author | Quality | Opens Conclude impact assessment |
| **Record nonconformance** | Open and none recorded | Quality | Opens Record or correct the nonconformance of an impact assessment |
| **Correct nonconformance** (under More) | Open and one recorded | Quality | Opens the same page to correct it with a reason |
| **Withdraw** (under More, red) | Open with no active hold placed through it and no outstanding Lab Ops request | Quality | Opens Withdraw impact assessment |
| **Record decision** / **Change decision** | Open; a row without or with a decision | Quality | Opens the decision form for that record |
| **Place hold** | Open, a lot row with no hold and a lot that is not cancelled | Quality | Opens Place hold |
| Lab Ops number | Delivered request | Any reader | Opens the nonconformance in Lab Ops, which checks access separately |
| **Cancel Lab Ops request** | Open with an undelivered request | Quality | Opens the form to cancel delivery with a reason |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Cause | `Assessment.cause` and the named record | Text | — | What failed |
| What happened | `Assessment.description` | Text | — | As written when started |
| Date found, Period of concern | `found_on`, `period_from`, `period_until` | Dates | — | The period decides which records are found |
| Quality-system reference | `Assessment.quality_reference` | Text | — | The deviation, CAPA or change record |
| Lab Ops status | `LabOpsStatus.status`, `checked_at`, `attempted_at` | Label, date and time | — | Open, Investigating, Corrective action, Verification or Closed with the last successful check time |
| Nonconformance | `Nonconformance.system`, `number`, `link`; `Assessment.evidence` | Text and link | — | The reference recorded, or after the conclusion what it kept: the reference or the reason none is needed |
| Started by, Started | `started_by`, `started_at` | Person, date and time | — | Who started it and when |
| Decided, Reason for the decision | `decided_at`, `decision_reason` | Date and time, text | — | When and why it was concluded or withdrawn |
| Revision | `Assessment.revision` | Integer | — | Raised by every change to the assessment or a record; signing pages bind to it |
| Record | `Item.test`, `lot`, `study`, `report` | Link | — | Test (T-n, code, lot), lot (number, material), study (identifier, lot) or certificate (number, lot) |
| Why it is in the assessment | `Item.basis`, `Item.origin` | Text | — | The reason a found record is named, or what quality wrote when adding it |
| Decision | `Item.decision`, `rationale`, `follow_up` | Choice and text | — | Affected or Not affected, with its reason and follow-up |
| Follow-up reference | `Item.follow_up_reference` | Text | — | The investigation, hold, certificate or quality record |
| Hold | `Item.hold` | Link | — | The quality hold placed through this record |

## Rules and hidden logic

- Where an additional test leads to its lot, the reason identifies the AT-n record. Linking this assessment when signing a difference on AT-n does not add a decision or follow-up here.

- The date found and both ends of the period of concern use the laboratory’s date format. Signing screens show the period as YYYY-MM-DD.
- A reason that names a worksheet gives its number. Search that number in **Resource use** to check the original step. The assessment includes each record once even if several uses led to it.
- **States**: Open, then Concluded or Withdrawn. Both are final; a closed assessment takes no more records, decisions or holds.
- **Not changed by the assessment**: the tests, lots, studies and certificates named keep their own state, revision and signatures. Anything done about them, such as a retest, a reassessment, a hold release or a certificate withdrawal or amendment, is done on their own pages.
- **Nonconformance**: at most one, recorded at the start, from the record or at the conclusion, and corrected only while open, by quality, with an audit event (`nonconformance.recorded`, `nonconformance.corrected`). Each change raises the assessment revision. The signed conclusion keeps it in its frozen evidence and the reference cannot change afterwards (service and database). The History lists these events. It sits beside the Quality-system reference, which is unchanged.
- **Records can only be added**: a record is never removed from an assessment, and each record appears once.
- **Conclude is hidden** while any record has no decision or the cause finds records not in the assessment; the notice says how many.
- **Withdraw is hidden** while a hold placed through the assessment is active or an undelivered Lab Ops request remains uncancelled. If delivery has stopped, cancel the request before withdrawing. A delivered reference stays on the record.
- **Reading**: the page reads the cause again each time it opens, so a record made since the start shows in "New records found". For a storage excursion the cause is read from the custody records again, so a move recorded since the start can add a lot or study.
- Events written by the assessment: `impact.started`, `impact.records_found`, `impact.record_added`, `impact.record_decided`, `impact.hold_placed`, `signed.impact_assessed`, `signed.withdrawn`.
- **Database guards**: assessments and records cannot be deleted; a concluded or withdrawn assessment cannot be changed; what an assessment or record is about, and why, cannot be edited; the revision never moves back; a record is added undecided, only while the assessment is open; a hold linked to a record stays linked.
- **Lab Ops request**: the record shows the waiting status or delivery refusal, or the returned number and link. Delivery attempts appear in History. Quality can select **Cancel Lab Ops request** on an open record while delivery is incomplete. The record identifies a waiting request kept by a signature if delivery finishes later.
- **Delivery stopped**: when Lab Ops refuses a request for good the record shows "Lab Ops delivery stopped." with the reason. That request does not count at the conclusion. Quality cancels it, then a reference is entered by hand.
- **Cancelled request**: until a reference is entered by hand, the Nonconformance fact reads "Lab Ops request cancelled" with "Cancelled by" the person and the time, followed by "Why the request was cancelled". It stays in History afterwards. A cancelled request does not count at the conclusion, and a new request cannot be made for the same record.
- **Lab Ops status** appears for a delivered request while its connection is configured. Before a successful check it says “Awaiting first check” or “No successful check yet”. A later failure leaves the last status and time visible with “Latest check failed”.
- The scheduled check leaves the record revision, signed conclusion, lot export and product review unchanged. Status changes, failures and recovery are audited separately from this record's history.

## Related pages

- [Impact assessments](/impact/)
- Record or correct the nonconformance of an impact assessment; Find affected records; Add record; Record decision; Place hold; Conclude impact assessment; Withdraw impact assessment
- [Resource use](/laboratory/uses/)
- Test, lot, stability study and certificate records (each row links to its own page)
- Hold record (releasing a hold)
