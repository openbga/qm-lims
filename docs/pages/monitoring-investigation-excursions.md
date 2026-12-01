---
title: Add excursions to an investigation
urls: monitoring:investigation_excursions
views: monitoring.views.investigation_excursions
templates: catalog/form.html
models: monitoring.Investigation, monitoring.Covered, monitoring.Reading, core.AuditEvent
reviewed: 2026-12-01
summary: Add excursions no investigation covers yet to an open investigation, up to 50 in all. Quality only.
---

## Common tasks

### Add excursions

1. Tick the [[Excursions]] to add. None is ticked at first.
2. Enter the [[Reason]] and select [[Add excursions]]. You return to the investigation.

### Leave without adding

1. Select [[Cancel]]. Nothing is added.

## Good to know

- Only excursions no investigation covers are listed. One covered elsewhere is not offered.
- An investigation covers at most 50 excursions, those already covered included.
- Added excursions cannot be removed, and their readings can no longer be corrected.
- Adding excursions does not make you an author of the findings. You can still conclude if you record none of them.

## Purpose

Adds excursions to an open investigation.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- A concluded investigation returns to it with "EI-n is concluded: it no longer changes." With no excursion left the page gives "No further excursion is waiting for an investigation." and returns to the investigation.

## Layout

- **Header**: title "Add excursions · EI-n" and an introduction: "Excursions no investigation covers yet, found since this one was opened or left out of it."
- **Record** panel: Investigation.
- **Form sections**: Excursions (one checkbox each, as on New investigation) and Change control (Reason), with a hidden expected revision. Buttons **Cancel** (to the investigation) and **Add excursions**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Add excursions** | Open, an excursion is waiting | Quality | Adds them; message "Excursions added to EI-n."; returns to the investigation |
| **Cancel** | Always | Quality | Returns to the investigation |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Excursions | `Covered.reading` | Checkboxes, at least one | Yes | The readings to add |
| Reason | audit reason | Text, max 2000 | Yes | Stored in the audit event |
| Expected revision (hidden) | `Investigation.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Checked on saving** (under the locks of the samples and the investigation): the investigation is open; the revision is unchanged ("Record changed. Reload before saving."); "Choose at least one excursion."; "No longer open excursions: reload the page and choose again."; "An investigation covers at most 50 excursions."; "A reason is required."
- **Effect**: the excursions are linked to the investigation, its revision rises by 1 and audit event `excursion_investigation.excursions_added` lists them with your reason.

## Related pages

- Excursion investigation record
- New investigation
