---
title: Record due date
urls: quality:event_deadline
views: quality.event_views.event_deadline
templates: catalog/form.html
models: quality.QualityEventDeadline, quality.QualityEventLink, core.AuditEvent
reviewed: 2026-12-14
summary: Record or update a due date supplied for a linked deviation or corrective action. The date applies to every current link to that event. Only quality can record it.
---

## Common tasks

### Record a date from the quality system

1. Check the [[Event type]] and [[Linked event]] against the source record.
2. Enter the [[Due date]] and, if given, the [[Event revision]].
3. Enter the [[Reason for the due date]] and select [[Record due date]].

### Record a revised deadline

1. Compare the [[Current due date]] and its revision with the new information.
2. Update the [[Due date]] or [[Event revision]]. Leave the revision empty if none was supplied.
3. Explain the change in [[Reason for the due date]] and select [[Record due date]].

## Good to know

- Leave a date unknown until the quality system supplies it. For an existing reminder that no longer applies, use [[Clear due date]] on the lot or test.
- The dashboard lists the event once when it is due, even if several lots are affected.
- Changing a date keeps the original entry. The quality system keeps the investigation, status and decisions.

## Purpose

Keep a shared reminder for a deviation or corrective action linked to one or more lots or submitted results.

## Who can use it

Sign-in and the quality role are required. Others receive 403. Anyone who can view a linked lot or test can read the dates that applied to it.

## Layout

The event type, system and number appear above the form, with the current date and its revision when available. The current values are filled in. The reason starts empty.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Record due date | Current deviation or corrective action with consistent event types | Quality | Returns to the lot or test with “Quality event due date recorded.” or “Quality event due date updated.” |
| Cancel | Always | Quality | Returns to the linked record without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Event type, Linked event | `QualityEventLink.kind`, `system`, `number` | Text | — | External event named on the link |
| Current due date, Due date revision | `QualityEventDeadline.due_on`, `external_revision` | Date, text | — | Most recent date and its source revision when given |
| Due date | `QualityEventDeadline.due_on` | Calendar date | Yes | Date supplied by the quality system, including a date already past |
| Event revision | `QualityEventDeadline.external_revision` | One line, up to 60 characters | No | Revision that supplied this date. The original link keeps its own revision |
| Reason for the due date | `QualityEventDeadline.reason` | Text, up to 2,000 characters | Yes | Why this date or revision applies |
| Expected deadline (hidden) | `QualityEventDeadline.replaces` | Integer | Yes | Last date entry, including a clearance, or zero for a first entry |

## Rules and hidden logic

- Current links with the same system and number, ignoring case, share one reminder. Correct differing event types before setting a date.
- Reopen the record if the link was corrected or withdrawn or someone has already changed the date. An unchanged date and revision are refused.
- The history and audit trail keep the date, source revision, person, time, reason and earlier entry (`quality_event.deadline_recorded` or `quality_event.deadline_updated`). A new date after clearing is an update.
- This action requires no signature and changes no hold, lot or test revision, decision or external record.

## Related pages

- Lot record, test record and Clear due date
- [Deviations and corrective actions due](/quality-events/due/) and [Quality dashboard](/dashboard/quality/)
