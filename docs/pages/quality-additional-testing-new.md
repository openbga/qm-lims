---
title: Open additional testing
urls: quality:additional_testing_new
views: quality.additional_testing_views.additional_testing_new
templates: catalog/form.html
models: quality.Lot, quality.Reassessment, sampling.LotAssignment, stability.ReserveCustody, analytical.AnalyticalTest
reviewed: 2026-12-15
summary: Quality opens a record for a complaint, return or other event on a released lot. Choose tests from the specification at release and identify the sample to test.
---

## Common tasks

### Test a portion already withdrawn from reserve

1. Choose the [[Reason for testing]] and enter the [[Event number]].
2. Under [[Tests at release]], select the tests you need.
3. Set [[Sample origin]] to [[Reserve withdrawal]] and choose the withdrawal. Check the reference and quantity.
4. Leave the returned or new sample fields empty and select [[Open additional testing]].

### Test a returned or newly taken sample

1. Enter the event details and select one or more tests.
2. Under [[Sample origin]], choose [[Sample returned by a customer]] or [[New sample of the stored lot]].
3. Enter the [[Sample reference]], [[Date taken or returned]], [[Quantity]], [[Quantity unit]], [[Containers]] and [[Storage]].
4. Leave [[Reserve withdrawal]] empty and select [[Open additional testing]].

## Good to know

- A withdrawal supplies the sample details from custody. It can be used for one testing record. Opening the testing takes nothing more from the reserve.
- Use the same number as the quality event on the lot to see its link on the new record. An event link is optional.
- The test choices come from the signed release, even if the specification has changed. A single sample cannot answer a test that requires separate results for each container.
- You can test a released lot past its retest or expiry date. Neither opening nor concluding this record changes those dates or puts the lot on hold.
- You cannot sign the comparison if you open the testing. Arrange for another quality person who takes no part in the tests or their review.

## Purpose

Open additional testing for an event and assign its tests together, preserving the original release results and any issued certificates.

## Who can use it

Sign-in and the **quality** role are required. Other accounts, including admin alone, receive 403. Only a released lot qualifies.

## Layout

The dialog shows the lot, material and status. **Event**, **Tests at release**, **Sample** and **Returned or new sample** group the fields. Cancel and the opening action are at the foot of the form.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Open additional testing** | The release can be verified and has eligible tests | Quality | Opens AT-n with the selected tests and goes to its record |
| **Cancel** | Always | Quality | Returns to the lot without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Lot, Material, Status | `Lot.number`, `material`, `state` | Display | — | Confirm the released lot |
| Reason for testing | `Reassessment.event` | Choice | Yes | Complaint, Return or Other event |
| Event number | `Reassessment.event_number` | Text, max 60 | Yes | Reference in the event system |
| Tests | `Reassessment.selected_tests` | Checkboxes | At least one | Name, code, acceptance criterion and source of each eligible required test at release |
| Sample origin | `Reassessment.origin` | Choice | Yes | Reserve withdrawal, Sample returned by a customer or New sample of the stored lot |
| Reserve withdrawal | `Reassessment.withdrawal` | Choice | Reserve only | Unused withdrawals of this lot, newest first, with custody and reserve identifiers, reference and quantity |
| Sample reference | `Reassessment.sample_reference` | Text, max 80 | Returned or new | Unique across additional testing and reassessments |
| Date taken or returned | `Reassessment.sampled_on` | Date | Returned or new | No later than today |
| Quantity | `Reassessment.quantity` | Decimal, 14 digits, up to 4 decimal places | Returned or new | Positive quantity available to the tests |
| Quantity unit | `Reassessment.quantity_unit` | Choice | Returned or new | mg, g, kg, mL, L or units (items) |
| Containers | `Reassessment.containers` | Text, max 200 | Returned or new | Identify the containers sampled or received |
| Storage | `Reassessment.storage` | Text, max 240 | Returned or new | Where the sample is stored |
| Expected revision, criteria (hidden) | `Lot.revision`, — | Integer, digest | Yes | Lot revision and test requirements shown when the form opened |

## Rules and hidden logic

- Quarantined, rejected and cancelled lots return to the lot with “Only a released lot can have additional testing.” Missing or unverifiable release evidence also prevents opening. The system checks the assignment and its digest against the signed disposition. It never substitutes the latest specification.
- Choose only listed tests. Include a dependent test's assay when it needs one. Duplicate or unavailable codes, a changed lot revision or changed criteria prevent assignment. Reopen the form to review changes.
- A reserve choice supplies the custody identifier, local withdrawal day, withdrawn quantity, reserve unit, containers and storage location. Other sample details must stay empty. For a returned or new sample all six details are required and no withdrawal may be selected.
- Opening checks the role and lot again under lock. The sample, event, test selection and assignment are saved together. Opening writes `lot.additional_testing_started` and each assignment writes `test.assigned`, attributed to the opener. No signature is taken here. Errors leave no partial testing record.
- A lot may have several open events and a separate reassessment. This action makes no decision about use, release, certificates, the complaint or the return.

## Related pages

- [Material lots](/lots/)
- Lot record
- Reserve sample record
- Additional testing record
