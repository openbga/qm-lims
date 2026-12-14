---
title: Withdraw quality event link
urls: quality:event_withdraw
views: quality.event_views.event_link
templates: catalog/form.html
models: quality.QualityEventLink, quality.QualityEventDeadline, quality.Lot, analytical.AnalyticalTest, core.AuditEvent
reviewed: 2026-12-14
summary: Withdraw an event link made in error. The history stays on the lot or test, and the external event stays as it was. Only quality can withdraw a link.
---

## Common tasks

### Withdraw a mistaken link

1. Check [[Linked event]] and the lot or test it names.
2. Enter the [[Reason for withdrawal]].
3. Select [[Withdraw quality event link]].

### Keep the link and correct its details instead

1. Select [[Cancel]].
2. On the original lot or test record, select [[Correct quality event link]].

## Good to know

- Withdrawal does not close the event, remove a hold or change a decision.
- The event number no longer finds the lot through this link. Other links to the same event stay in effect.
- You cannot edit a withdrawn link. Use [[Link quality event]] on the correct record if needed.

## Purpose

End a mistaken association without losing the original reference.

## Who can use it

Sign-in and the quality role are required. Others have no action and receive 403. Withdraw a result link from the test record.

## Layout

The source lot, material, status, original lot or test revision and linked event appear above the reason. For a test the record includes the result at linking.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Withdraw quality event link | Always | Quality | Records the withdrawal, returns to the lot or test and shows “Quality event link withdrawn.” |
| Cancel | Always | Quality | Returns without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Lot, Material, Status | `Lot.number`, `material`, `state` | Text | — | Source lot |
| Linked event | `QualityEventLink.replaces` | Reference | — | Current event type, system, number and revision if stated |
| Lot revision or Test revision, Test, Result at linking | `QualityEventLink.subject_revision`, `test`, `result` | Integer, record, text | — | The original revision and, for a test, its submitted result |
| Reason for withdrawal | `QualityEventLink.reason` | Text, up to 2,000 characters | Yes | Why this link should no longer stand |
| Expected revision (hidden) | `Lot.revision` or `AnalyticalTest.revision` | Integer | Yes | Current revision when you opened the form |

## Rules and hidden logic

- A shared due date stays current on the remaining links. Withdrawing the last link removes the reminder from the dashboard. Linking the same event again starts without a date.
- Only a current link can be withdrawn. Opening a replaced or withdrawn link returns to the record. If the lot, test or link changed, review the record before trying again.
- The withdrawal adds a record with the same reference and original subject. It keeps your name, the time and reason in the history and audit trail (`quality_event.link_withdrawn`). No signature is required.
- The external record stays unchanged. The lot export includes the original link and the withdrawal.

## Related pages

- [Material lots](/lots/), lot record and test record
- Link quality event and Correct quality event link
