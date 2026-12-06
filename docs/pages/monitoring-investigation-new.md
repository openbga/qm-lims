---
title: New excursion investigation
urls: monitoring:investigation_new
views: monitoring.views.investigation_new
templates: catalog/form.html
models: monitoring.Investigation, monitoring.Covered, monitoring.CoveredTrend, monitoring.Reading, core.AuditEvent
reviewed: 2026-12-06
summary: Open an excursion investigation for chosen excursions and trend alerts no investigation covers yet, from one point or several, at most 50 of each. Quality only. Findings are recorded afterwards and another quality person concludes it.
---

## Common tasks

### Open an investigation

1. Keep ticked the [[Excursions]] and [[Trend alerts]] to look into together, such as those of one point or of points that may share a cause. Untick the others.
2. Enter the [[Reason]] and select [[Open investigation]]. The investigation opens.

### Leave without opening

1. Select [[Cancel]]. Nothing is opened and the excursions stay uninvestigated.

## Good to know

- Coming from a point or a sample, only that point's excursions and trend alerts are ticked. Coming from the lists, all are ticked, up to 50 of each. Others are listed and can be ticked.
- You can add more excursions and trend alerts while the investigation is open.
- An investigation covers at most 50 excursions and at most 50 trend alerts, and each belongs to one investigation only.
- Opening an investigation is not authorship of its findings: you can still conclude it if you record none of the findings or the covered samples' data.

## Purpose

Opens an investigation of excursions.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- With no excursion or trend alert waiting the page gives "No excursion or trend alert is waiting for an investigation." and returns to the point (when you came from one) or the Excursions list.

## Layout

- **Header**: title "New investigation" and an introduction: "Choose the excursions and trend alerts to investigate together: those of one point, or of points that may share a cause, such as one room or one water loop. Further ones can be added while the investigation is open."
- **Form sections**: Excursions (one checkbox each: "CODE · MS-n · parameter · reading · level · taken"), the help reads "The readings this investigation covers, at most 50."; Trend alerts (one checkbox each: "CODE · MS-n · parameter · reading · taken · what the rules found"), the help reads "The readings whose trend alert this investigation covers, at most 50."; Change control (Reason). A list with nothing to choose is left out. Buttons **Cancel** and **Open investigation**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Open investigation** | An excursion or trend alert is waiting | Quality | Creates the investigation as open; message "EI-n opened."; opens the investigation |
| **Cancel** | Always | Quality | Returns to the point or the Excursions list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Excursions | `Covered.reading` | Checkboxes, at most 50 | One of the two lists needs a tick | The readings this investigation covers |
| Trend alerts | `CoveredTrend.reading` | Checkboxes, at most 50 | One of the two lists needs a tick | The readings whose trend alert this investigation covers |
| Reason | audit reason | Text, max 2000 | Yes | Stored in the audit event |

## Rules and hidden logic

- **Excursions offered**: current readings beyond an alert level or action limit that no investigation covers, ordered by point code, then time taken. **Trend alerts offered**: those of the readings no investigation covers yet, in the same order.
- **Checked again on saving** (under the locks of the samples concerned): "Choose at least one excursion or trend alert."; "An investigation covers at most 50 trend alerts."; "No longer open trend alerts: reload the page and choose again." when an alert was covered or no longer stands meanwhile; "An investigation covers at most 50 excursions."; "No longer open excursions: reload the page and choose again." when one was covered or corrected meanwhile; "A reason is required."
- **Effect**: the investigation is created open at revision 1, opened by you, and each excursion is linked to it with its reading, and each trend alert with what each rule found at that moment. Audit event `excursion_investigation.opened` lists the excursions and the trend alerts with your reason.
- **Immutability**: a covered excursion or trend alert never leaves the investigation, and its reading can no longer be corrected.

## Related pages

- [Excursions](/monitoring/excursions/)
- [Trend alerts](/monitoring/trend-alerts/)
- Monitoring point record
- Excursion investigation record (opens after saving)
