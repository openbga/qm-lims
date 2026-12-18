---
title: Additional testing
urls: quality:additional_testing_detail
views: quality.additional_testing_views.additional_testing_detail
templates: ops/record.html
models: quality.Lot, quality.Reassessment, quality.QualityEventLink, stability.ReserveCustody, analytical.AnalyticalTest, analytical.IsolateIdentification, impact.Assessment, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-15
summary: Follow testing for an event after release. Compare each new result with the signed release, check what still needs review and read the independent quality conclusion.
---

## Common tasks

### Trace the sample to the event

1. Check the [[Reason for testing]] and [[Event number]]. Follow the [[Quality event]] link when one is available.
2. Check [[Sample origin]] and the sample details. For a reserve, follow the withdrawal number to its custody record.
3. Read [[Used by tests]] to see each recorded use and what remains.

### Find and review a result

1. Under [[Tests]], select the test number to open its record and work on the result.
2. Return here and compare [[Result and status]] with [[At release]] and the [[Acceptance criterion]]. For sample-unit plans, compare the outcomes and check the individual readings in each test.
3. Check [[Testing in progress]] for outstanding work such as an investigation.

### Conclude or read a comparison

1. If you are the independent quality signer, select [[Conclude additional testing]] when all the work is complete.
2. On a concluded record, read [[Conclusion]] and [[Reason for signing]]. For a difference, check the assessment or the explanation.

## Good to know

- A failing result needs an investigation. It holds this comparison open and leaves the signed release intact.
- You cannot sign the comparison if you opened the testing, produced its data or reviewed a result, even with the quality role. This includes reviews of earlier identifications.
- An event can have the same number as a quality event link on the lot. The links shown here reflect the current lot record.
- Additional testing neither changes the material's dates nor decides whether the lot may be used. Any hold requires separate action.

## Purpose

Bring the event, sample, tests and signed comparison together under an AT-n record separate from the lot's release tests and retest-date reassessments.

## Who can use it

Signed-in analysts, reviewers, quality staff, admins and auditors can view the record. Others receive 403. Each linked page checks its own permissions. Only independent quality staff can conclude.

## Layout

- The header identifies the testing and lot, revision and status. A notice lists outstanding work or warns of an out-of-specification result.
- Details identify the lot, event, sample and opener. After signing they also show the conclusion and follow-up.
- **Tests** lists each test and repeat in code and record order. The empty message is “No tests assigned.” **Used by tests** includes withdrawn uses. Its empty message is “No test recorded a quantity used of this sample.” **Isolates** appears when applicable.
- Signatures and history show who took each recorded action and when.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Lot number | Always | All viewers | Returns to the lot |
| Quality event reference | A current matching link has a web address | All viewers | Opens the external event |
| Withdrawal number | Sample came from reserve | All viewers | Opens the reserve and its custody |
| Test number | In the tests and sample use tables | All viewers | Opens the test for recording, review or investigation |
| Isolate number | An isolate is recorded | All viewers | Opens its identification and review |
| **Conclude additional testing** | Open, ready, independent signer | Quality | Opens the comparison for signature |
| Impact assessment number | A difference has a linked assessment | All viewers | Opens the assessment |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Record, status, revision | `Reassessment.id`, `state`, `outcome`, `revision` | Display | — | AT-n, Open, Results agree or Results differ, and current revision |
| Lot | `Reassessment.lot` | Display | — | Lot number and material |
| Reason for testing, Event number, Quality event | `Reassessment.event`, `event_number`, `QualityEventLink.number` | Display | — | Complaint, return or other event, its reference and matching current links |
| Sample origin, Reserve withdrawal or Sample reference | `Reassessment.origin`, `withdrawal`, `sample_reference` | Display | — | Custody and reserve identifiers or the returned or new sample |
| Date taken or returned, Quantity, Containers, Storage | `Reassessment.sampled_on`, `quantity`, `quantity_unit`, `containers`, `storage` | Date, amount with unit, text | — | Details at opening |
| Opened by, Opened | `Reassessment.started_by`, `started_at` | Person, time | — | Who chose and assigned the tests |
| Test, Result and status | `AnalyticalTest` | Display | — | Number, name, kind, reportable result with unit when available and progress or review outcome |
| At release, Acceptance criterion | `Lot.disposition_evidence`, `AnalyticalTest.requirement` | Display | — | Signed result and sample or supplier certificate, and the criterion from that specification |
| Used by tests, Isolates | — | Display | — | Test, amount, time, recorder, status and note for uses, with balance when counted. Identification and review where applicable |
| Conclusion, Concluded, Reason for signing | `Reassessment.outcome`, `decided_at`, `decision_reason` | Display | — | Signed comparison, time and rationale |
| Impact assessment, Why no assessment is needed | `Reassessment.impact_assessment`, `no_assessment_reason` | Display | — | Assessment number, title and current state or the signer's explanation |

## Rules and hidden logic

- Matching quality event links belong to this lot, are current and match the event number without regard to case. Removing a link leaves the recorded number intact.
- Each result follows the normal analyst, equipment, reagent, review and investigation checks. Test details and evidence changes advance this record's revision. Only the chosen test codes count. A confirmed failure requires a difference.
- Until testing is complete or where the signer is involved, quality sees the refusal in place of the signing action. Opening this page is read-only. The signed comparison closes the record and prevents further test changes.
- These results do not replace release results, hold the lot, change certificates or set a new retest date. The lot record export and product review data list additional testing separately.

## Related pages

- [Material lots](/lots/)
- Open additional testing
- Test record
- Conclude additional testing
