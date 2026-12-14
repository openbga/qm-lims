---
title: Correct quality event link
urls: quality:event_correct
views: quality.event_views.event_link
templates: catalog/form.html
models: quality.QualityEventLink, quality.QualityEventDeadline, quality.Lot, analytical.AnalyticalTest, core.AuditEvent
reviewed: 2026-12-14
summary: Correct the reference to an external event. The earlier reference stays in the history. Only quality can correct a link.
---

## Common tasks

### Correct the event number

1. Check [[Linked event]] and the lot or test it names.
2. Replace the [[Event number]]. Check that [[Link]] still points to the right record.
3. Enter the [[Reason for correction]] and select [[Correct quality event link]].

### Keep a later revision of the external record

1. Enter the new [[Event revision]] and update [[Link]] if the address changed.
2. Enter the [[Reason for correction]] and select [[Correct quality event link]].

## Good to know

- This keeps the original lot or result. For a different record, withdraw the link and add one from that record instead.
- A result link refers to the submission shown when first linked. A reviewer may have returned that result since.
- Anyone who can see the lot or test can read the history. Keep personal details and credentials out of the fields.

## Purpose

Correct an event reference while keeping the earlier link, who recorded it and why.

## Who can use it

Sign-in and the quality role are required. Others have no action and receive 403. Correct a result link from its test record, even when you first saw it on the lot.

## Layout

The record above the form identifies the source lot, the original lot or test revision and the linked event. For a test it also gives the result at linking. The current reference is filled in. The reason starts empty.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Correct quality event link | Always | Quality | Adds a replacement, returns to the lot or test and shows “Quality event link corrected.” |
| Cancel | Always | Quality | Returns without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Lot, Material, Status | `Lot.number`, `material`, `state` | Text | — | Current source lot |
| Linked event | `QualityEventLink.replaces` | Reference | — | The event being corrected |
| Lot revision or Test revision, Test, Result at linking | `QualityEventLink.subject_revision`, `test`, `result` | Integer, record, text | — | Original revision and, for a test, original submitted result |
| Event type | `QualityEventLink.kind` | Choice | Yes | Deviation, Corrective action, Preventive action, Change or Complaint |
| Quality system | `QualityEventLink.system` | Text, up to 80 characters | Yes | The system that holds the event |
| Event number | `QualityEventLink.number` | Text, up to 60 characters | Yes | Its number in that system |
| Event revision | `QualityEventLink.external_revision` | Text, up to 60 characters | No | Revision of the external record |
| Link | `QualityEventLink.link` | Web address, up to 500 characters | No | HTTP or HTTPS without a user name or password |
| Reason for correction | `QualityEventLink.reason` | Text, up to 2,000 characters | Yes | What was wrong or what changed |
| Expected revision (hidden) | `Lot.revision` or `AnalyticalTest.revision` | Integer | Yes | Current revision at opening, which may be later than the original revision |

## Rules and hidden logic

- A correction to the same system, number and type keeps its current reminder. A different event or type takes only its own current date. If this ends the last link to the original event, its date stays in the history.
- Use one line each for the system, event number and revision. Another current link to the same system and number, ignoring case, is refused on this lot or this submission.
- “The correction changes nothing.” means that all five reference fields match the current link. Changing only the reason is insufficient.
- Only a current link can be corrected. If it was corrected or withdrawn, or the lot or test changed, review the record again. Opening a replaced or withdrawn link returns you to the record.
- The server adds a replacement and records your name, the time, reason, previous and new reference in the audit trail (`quality_event.link_corrected`). No signature, hold or scientific decision changes.

## Related pages

- Lot record, test record and [Material lots](/lots/)
- Link quality event and Withdraw quality event link
