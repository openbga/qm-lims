---
title: Link quality event
urls: quality:lot_event_new, quality:test_event_new
views: quality.event_views.event_link
templates: catalog/form.html
models: quality.QualityEventLink, quality.QualityEventDeadline, quality.Lot, analytical.AnalyticalTest, core.AuditEvent
reviewed: 2026-12-14
summary: Connect a lot or a submitted test result to a deviation, corrective action, preventive action, change or complaint in the quality system. Only quality can add links.
---

## Common tasks

### Link the lot to a complaint

1. On the lot record, select [[Link quality event]] in [[Quality events]].
2. Choose [[Complaint]] under [[Event type]]. Enter the [[Quality system]] and [[Event number]].
3. If the record has a revision or permanent web address, add it under [[Event revision]] or [[Link]].
4. Enter the [[Reason for linking]] and select [[Link quality event]].

### Link the result that the event concerns

1. Start from the test record. Select [[Link quality event]].
2. Check the test number, [[Result at linking]] and [[Test revision]].
3. Enter the event details and your [[Reason for linking]]. Select [[Link quality event]].
4. To find every affected lot, search for the event number in [[Find lot]] on [[Material lots]].

## Good to know

- A link places no hold and does not change a decision. Assess impact and place any needed holds separately.
- A result link stays with the original submission if a reviewer returns the test. A later submission can have its own link.
- Keep personal details and credentials out of the reference and reason. The lot export includes both, even after a correction or withdrawal.

## Purpose

Identify the external quality record that concerns this lot or result. Keep the investigation, actions and status in the quality system.

## Who can use it

Sign-in and the quality role are required. Other roles have no action and receive 403 if they open the form directly. Anyone who can read the lot or test can see its links.

## Layout

The record above the form identifies the lot, material and status. It shows the lot revision or, for a test, the test, submitted result with its unit and test revision. The form ends with **Cancel** and **Link quality event**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Link quality event | Always | Quality | Records the reference, returns to the lot or test and shows “Quality event linked.” |
| Cancel | Always | Quality | Returns without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Lot, Material, Status | `Lot.number`, `material`, `state` | Text | — | The source lot, including for a pull or reassessment |
| Lot revision | `QualityEventLink.subject_revision` | Integer | — | Lot revision when the link is added to a lot |
| Test, Result at linking, Test revision | `QualityEventLink.test`, `result`, `subject_revision` | Record, text, integer | — | For a result link, the test, submitted result and its test revision |
| Event type | `QualityEventLink.kind` | Choice | Yes | Deviation, Corrective action, Preventive action, Change or Complaint |
| Quality system | `QualityEventLink.system` | Text, up to 80 characters | Yes | Where to find the event |
| Event number | `QualityEventLink.number` | Text, up to 60 characters | Yes | Stable reference in that system |
| Event revision | `QualityEventLink.external_revision` | Text, up to 60 characters | No | Revision of the external record |
| Link | `QualityEventLink.link` | Web address, up to 500 characters | No | HTTP or HTTPS address without a user name or password |
| Reason for linking | `QualityEventLink.reason` | Text, up to 2,000 characters | Yes | Why the event concerns this lot or result |
| Expected revision (hidden) | `Lot.revision` or `AnalyticalTest.revision` | Integer | Yes | The record version you saw |

## Rules and hidden logic

- A deviation or corrective action shares the current reminder on other links to the same event. If there is no reminder, use **Record due date** on the linked record when the quality system supplies a date.
- Lot links are available in any state. Result links require a submitted result. Without one, opening the form returns to the test with “There is no submitted result to link. You can link the event to the lot.”
- A result link keeps the submitted result, submission time and test revision. A return or a new submission leaves that reference intact.
- Enter the system, number and event revision on one line each. The system and number together identify one current link per lot or per submitted result, ignoring case. For a duplicate, correct the existing link instead.
- The server rechecks the record revision. If it has changed, reopen the form and check the record again. Validation errors keep your entries.
- The link records your name, time and reason in the audit trail (`quality_event.link_recorded`). It requires no signature, adds no hold and changes no signed record.

## Related pages

- [Material lots](/lots/), lot record and test record
- Correct quality event link and Withdraw quality event link
