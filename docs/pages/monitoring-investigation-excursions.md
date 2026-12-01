---
title: Add excursions or alerts to an investigation
urls: monitoring:investigation_excursions
views: monitoring.views.investigation_excursions
templates: catalog/form.html
models: monitoring.Investigation, monitoring.Covered, monitoring.CoveredTrend, monitoring.Reading, core.AuditEvent
reviewed: 2026-12-01
summary: Add excursions and trend alerts no investigation covers yet to an open investigation, up to 50 of each in all. Quality only.
---

## Common tasks

### Add excursions or trend alerts

1. Tick the [[Excursions]] or [[Trend alerts]] to add. None is ticked at first.
2. Enter the [[Reason]] and select [[Add to investigation]]. You return to the investigation.

### Leave without adding

1. Select [[Cancel]]. Nothing is added.

## Good to know

- Only excursions and trend alerts no investigation covers are listed. One covered elsewhere is not offered.
- An investigation covers at most 50 excursions and at most 50 trend alerts, those already covered included.
- What is added cannot be removed, and the readings can no longer be corrected.
- Adding them does not make you an author of the findings. You can still conclude if you record none of them.

## Purpose

Adds excursions and trend alerts to an open investigation.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- A concluded investigation returns to it with "EI-n is concluded: it no longer changes." With no excursion or trend alert left the page gives "No further excursion or trend alert is waiting for an investigation." and returns to the investigation.

## Layout

- **Header**: title "Add excursions or alerts · EI-n" and an introduction: "Excursions and trend alerts no investigation covers yet, found since this one was opened or left out of it."
- **Record** panel: Investigation.
- **Form sections**: Excursions and Trend alerts (one checkbox each, as on New investigation; a list with nothing to choose is left out) and Change control (Reason), with a hidden expected revision. Buttons **Cancel** (to the investigation) and **Add to investigation**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Add to investigation** | Open, an excursion or trend alert is waiting | Quality | Adds them; message "Added to EI-n."; returns to the investigation |
| **Cancel** | Always | Quality | Returns to the investigation |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Excursions | `Covered.reading` | Checkboxes | One of the two lists needs a tick | The readings to add as excursions |
| Trend alerts | `CoveredTrend.reading` | Checkboxes | One of the two lists needs a tick | The readings whose trend alert is added |
| Reason | audit reason | Text, max 2000 | Yes | Stored in the audit event |
| Expected revision (hidden) | `Investigation.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Checked on saving** (under the locks of the samples and the investigation): the investigation is open; the revision is unchanged ("Record changed. Reload before saving."); "Choose at least one excursion or trend alert."; "No longer open excursions: reload the page and choose again."; "No longer open trend alerts: reload the page and choose again."; "An investigation covers at most 50 excursions."; "An investigation covers at most 50 trend alerts."; "A reason is required."
- **Effect**: the excursions and trend alerts (with what each rule found at that moment) are linked to the investigation, its revision rises by 1 and audit event `excursion_investigation.excursions_added` lists them with your reason.

## Related pages

- Excursion investigation record
- New investigation
