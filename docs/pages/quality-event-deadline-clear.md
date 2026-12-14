---
title: Clear due date
urls: quality:event_deadline_clear
views: quality.event_views.event_deadline
templates: catalog/form.html
models: quality.QualityEventDeadline, quality.QualityEventLink, core.AuditEvent
reviewed: 2026-12-14
summary: Remove a reminder that no longer applies to a deviation or corrective action. The quality system and the original date stay unchanged. Only quality can clear a date.
---

## Common tasks

### Clear a reminder after external resolution

1. Check [[Linked event]] and [[Current due date]] against the quality system.
2. Enter the [[Event revision]] if supplied and the [[Reason for clearing]].
3. Select [[Clear due date]].

### Keep the reminder with a new date

1. Select [[Cancel]] to return to the linked record.
2. Use [[Record due date]] to enter the replacement date.

## Good to know

- Clearing applies across all current links to the same event, including those on other lots and results.
- This leaves the event in the quality system unchanged. Clearing a reminder cannot close an investigation or remove a hold.
- The previous date and the reason for clearing remain visible in [[Quality event due date history]].

## Purpose

Remove the local reminder when the source date no longer applies.

## Who can use it

Sign-in and the quality role are required. Others receive 403.

## Layout

The form identifies the linked event and current date with its source revision if given. The new revision and reason start empty.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Clear due date | Current deviation or corrective action with a recorded date and consistent event types | Quality | Returns to the linked record with “Quality event due date cleared.” |
| Cancel | Always | Quality | Returns to the linked record without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Event type, Linked event | `QualityEventLink.kind`, `system`, `number` | Text | — | External event named on the link |
| Current due date, Due date revision | `QualityEventDeadline.due_on`, `external_revision` | Date, text | — | Date being cleared and its source revision when given |
| Event revision | `QualityEventDeadline.external_revision` | One line, up to 60 characters | No | Revision that supplied this change |
| Reason for clearing | `QualityEventDeadline.reason` | Text, up to 2,000 characters | Yes | Why the reminder no longer applies |
| Expected deadline (hidden) | `QualityEventDeadline.replaces` | Integer | Yes | Date entry shown when the page opened |

## Rules and hidden logic

- The date is shared across current links with the same system and number, ignoring case. Conflicting event types must be corrected first.
- If there is no date to clear, or the date or link changed after opening the page, review the latest record before trying again.
- The history and audit trail retain the earlier date and add your name, time, reason and optional source revision (`quality_event.deadline_cleared`). A cleared date stays off the dashboard until a new date is recorded and comes due.
- This requires no signature and changes no lot or test revision or decision. All current links remain.

## Related pages

- Lot record, test record and Record due date
- [Deviations and corrective actions due](/quality-events/due/) and [Quality dashboard](/dashboard/quality/)
