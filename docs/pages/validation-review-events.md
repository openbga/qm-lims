---
title: Review exception events
urls: validation:review_events
views: validation.review_views.review_events
templates: validation/review_events.html
models: validation.PeriodicReview, core.AuditEvent
reviewed: 2026-12-14
summary: The audit events of one exception list of an audit trail review, oldest first. Read them for what the review asks you to look for; a concluded review shows the events its signature froze.
---

## Common tasks

### Read an exception list

1. On the review, select a list name in [[Exceptions]].
2. Read the guidance above the table and go through the events.
3. Select a record to open its audit history.

### Find an event

1. Type words in [[Search]] and select [[Apply]].

## Good to know

- Each event is listed once, under the first list it belongs to.
- On a concluded review the list is the one frozen at the conclusion, not the audit trail as it is now.
- Refused signatures and sign-in controls are about a person; the other lists are things people did.
- A cancelled review, and access and system reviews, have no event lists.

## Purpose

Lists the audit events of one exception category of an audit trail review so the reviewer can examine them.

## Who can use it

- Sign-in required. **quality**, **auditor** and **admin**; others receive 403.
- 404 for an unknown list, a cancelled review, or a review that is not an audit trail review.

## Layout

- Breadcrumbs (Validation, Periodic reviews, PR-n, the list name), title "<list name> · PR-n", an introduction naming what to look for, "The events of <period>, oldest first" (", as the conclusion froze them." for a concluded review), a filter bar **Search**, and the table. Empty: "No events in this list."
- Columns: **When** (sortable), **By**, **Action**, **Record**, **Reason**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Record | Every row | Any viewer | Opens the audit trail filtered to that record |
| Heading **When** | Always | Any viewer | Reverses the order |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | `AuditEvent.action`, `.reason` | Text, max 100 | No | Case-insensitive match in the action or reason |
| When | `AuditEvent.occurred_at` | Date and time | — | When the event happened |
| By | `AuditEvent.actor` | Person | — | Who acted |
| Action | `AuditEvent.action` | Text | — | The audit action |
| Record | `AuditEvent.object_type`, `.object_id` | Text | — | The record concerned |
| Reason | `AuditEvent.reason` | Text, first 500 characters | — | The reason recorded |

## Rules and hidden logic

- The period above the table uses the laboratory’s date format. Each event keeps its recorded time and time zone.
- **Lists**: Refused signatures and sign-in controls; Changes to other people's accounts; Corrections of recorded data; Results returned, invalidated, superseded or not completed; Withdrawals, cancellations and rejections; Configuration approved, superseded or retired.
- **Open review**: events of the period from the audit trail now. **Concluded**: the event ids the signature froze.

## Related pages

- Periodic review record
- [Audit trail](/audit/)
