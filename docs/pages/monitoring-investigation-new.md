---
title: New excursion investigation
urls: monitoring:investigation_new
views: monitoring.views.investigation_new
templates: catalog/form.html
models: monitoring.Investigation, monitoring.Covered, monitoring.Reading, core.AuditEvent
reviewed: 2026-12-01
summary: Open an excursion investigation for chosen excursions no investigation covers yet, from one point or several, at most 50. Quality only. Findings are recorded afterwards and another quality person concludes it.
---

## Common tasks

### Open an investigation

1. Keep ticked the [[Excursions]] to look into together, such as those of one point or of points that may share a cause. Untick the others.
2. Enter the [[Reason]] and select [[Open investigation]]. The investigation opens.

### Leave without opening

1. Select [[Cancel]]. Nothing is opened and the excursions stay uninvestigated.

## Good to know

- Coming from a point or a sample, only that point's excursions are ticked. Coming from the lists, all are ticked, up to 50. Others are listed and can be ticked.
- You can add more excursions while the investigation is open.
- An investigation covers at most 50 excursions, and an excursion belongs to one investigation only.
- Opening an investigation is not authorship of its findings: you can still conclude it if you record none of the findings or the covered samples' data.

## Purpose

Opens an investigation of excursions.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- With no excursion waiting the page gives "No excursion is waiting for an investigation." and returns to the point (when you came from one) or the Excursions list.

## Layout

- **Header**: title "New investigation" and an introduction: "Choose the excursions to investigate together: those of one point, or of points that may share a cause, such as one room or one water loop. Further excursions can be added while the investigation is open."
- **Form sections**: Excursions (one checkbox each: "CODE · MS-n · parameter · reading · level · taken"), the help reads "The readings this investigation covers, at most 50."; Change control (Reason). Buttons **Cancel** and **Open investigation**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Open investigation** | An excursion is waiting | Quality | Creates the investigation as open; message "EI-n opened."; opens the investigation |
| **Cancel** | Always | Quality | Returns to the point or the Excursions list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Excursions | `Covered.reading` | Checkboxes, at least one, at most 50 | Yes | The readings this investigation covers |
| Reason | audit reason | Text, max 2000 | Yes | Stored in the audit event |

## Rules and hidden logic

- **Excursions offered**: current readings beyond an alert level or action limit that no investigation covers, ordered by point code, then time taken.
- **Checked again on saving** (under the locks of the samples concerned): "Choose at least one excursion."; "An investigation covers at most 50 excursions."; "No longer open excursions: reload the page and choose again." when one was covered or corrected meanwhile; "A reason is required."
- **Effect**: the investigation is created open at revision 1, opened by you, and each excursion is linked to it with its reading. Audit event `excursion_investigation.opened` lists the excursions with your reason.
- **Immutability**: a covered excursion never leaves the investigation, and its reading can no longer be corrected.

## Related pages

- [Excursions](/monitoring/excursions/)
- Monitoring point record
- Excursion investigation record (opens after saving)
