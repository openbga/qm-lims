---
title: Deviations and corrective actions due
urls: quality:events_due
views: quality.event_views.events_due
templates: ops/list.html
models: quality.QualityEventDeadline, quality.QualityEventLink
reviewed: 2026-12-14
summary: Review linked deviations and corrective actions with a recorded date due today or earlier. Each event appears once. Only quality can open this list.
---

## Common tasks

### Check the earliest date

1. Start at the top of the list, ordered by [[Due date]].
2. Open the [[Linked record]] to see the event reference and its date history.

### Update a due date

1. Select the number under [[Event]].
2. Check the new date against the quality system and use [[Record due date]].

### Clear a reminder that no longer applies

1. Open the [[Linked record]] and find the event under [[Quality events]].
2. Select [[Clear due date]], give a reason and confirm.

## Good to know

- A single reminder covers all current links to the same event. Use [[Find lot]] on the material lots page to find other affected lots by event number.
- An empty list means no recorded reminders are due. Unknown dates and conflicting event types need attention on the linked records.
- The quality system keeps the current status. Staff record dates and changes here manually.

## Purpose

Follow up dates supplied for linked deviations and corrective actions. This list and the quality dashboard use the same records.

## Who can use it

Sign-in and the quality role are required. Other roles have no link and receive 403 if they open the list.

## Layout

The introduction gives the last date included. A paged table shows the event number and system, due date, type, optional revision and one linked lot or test. With no entries the page says “No linked deviation or corrective action is due.”

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Event number | Per row | Quality | Opens Record due date for the event |
| Linked record | Per row | Quality | Opens the quality events on a current lot or test |
| Event, Due date, Type | Rows present | Quality | Sorts the full list by that column and toggles direction |
| Rows per page, page links | When paging is available | Quality | Changes the number of rows or the page shown |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Event | `QualityEventDeadline.number`, `system` | Text | — | Number and system on the date entry |
| Due date | `QualityEventDeadline.due_on` | Calendar date | — | Date recorded for the event |
| Type | `QualityEventDeadline.kind` | Choice | — | Deviation or Corrective action |
| Event revision | `QualityEventDeadline.external_revision` | Text | — | Source revision for this date, when supplied |
| Linked record | `QualityEventLink.lot` or `test` | Reference | — | First current link in recording order |

## Rules and hidden logic

- The list and the current due date on a lot or test use the laboratory’s date format. Forms, history and exports keep YYYY-MM-DD.
- The cutoff is today in the site's time zone. Future, unknown and cleared dates stay out. The list never infers external status.
- Current links with the same system and number, ignoring case, share a row. Conflicting event types must be corrected before the row appears. A replaced or withdrawn link cannot keep a row here.
- The default order is earliest date first, then entry number. Sorting by Event uses system then number. The default is 25 rows per page, with 50 and 100 also available.
- Opening the list requires no signature, changes no record and adds no audit event. Recording or clearing a date has its own reason and audit event.

## Related pages

- [Quality dashboard](/dashboard/quality/) and [Material lots](/lots/)
- Record due date, Clear due date and the linked lot or test
