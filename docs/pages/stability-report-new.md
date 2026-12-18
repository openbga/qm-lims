---
title: New stability report
urls: stability:report_new
views: stability.report_views.report_new
templates: ops/form.html
models: stability.StabilityReport, stability.StabilityReportStudy, stability.Study, stability.Protocol, core.AuditEvent
reviewed: 2026-12-16
summary: Write an interim or final report of a stability study, or a summary of every study of a protocol, with your conclusion. What the record holds now is frozen with it. Quality only.
---

## Common tasks

### Write an interim report of a study

1. On the study's page, select [[Write report]].
2. Enter the [[Conclusion]] and the [[Reason]].
3. Select [[Write report]]. You go to the new report, which awaits another quality person's signature.

### Write the final report of a closed study

1. On the closed study's page, select [[Write final report]].
2. Enter the [[Conclusion]] and the [[Reason]], then select [[Write report]].

### Write a protocol summary

1. On the protocol's page, open [[More]] and select [[Write summary]].
2. Enter the [[Conclusion]], including any interim conclusions, and the [[Reason]], then select [[Write report]].

## Good to know

- The report holds the record as it is when you select Write report. Results reviewed later appear only in a later report.
- You cannot sign your own report. Another quality person does.
- Only one report of a study, or one summary of a protocol, can await signature at a time.
- A final report needs a closed study, and an interim report an active one.
- Writing a report does not change the study or its lot. A study can be closed without one.

## Purpose

Writes a stability report with its conclusion. The report freezes the protocol version, the lots and container closures, every reviewed result by condition and time point with its criterion, the time points not yet tested or reviewed, missed pulls, investigations, out-of-trend alerts and the concluded shelf-life evaluations that use the studies.

## Who can use it

- Sign-in required. **quality** role only; others receive 403 for the page and for the form.

## Layout

- Breadcrumbs (Stability and retention, Reports, New report), a title naming the kind and the study or protocol ("Interim report · STB-TEST-001", "Final report · STB-TEST-001" or "Summary · SYN-PROTOCOL"), an introduction saying what the report will hold, the form, **Cancel** and **Write report**.
- When the report cannot be written now, the reason shows above the form when the page opens.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Write report** | Always | Quality | Writes the report; message "SR-n written. Another quality person signs it."; opens the report |
| **Cancel** | Always | Quality | Returns to the study or the protocol |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Study (address) | `study` | `?study=` record number | One of the two | The study of an interim or final report |
| Protocol (address) | `protocol` | `?protocol=` record number | One of the two | The protocol version a summary is written from; it covers every study of the protocol code |
| Kind (hidden) | `kind` | Interim, final or summary | Yes | The kind offered when the page opened |
| Conclusion | `conclusion` | Text, max 8000 | Yes | Whether the product remains within its criteria under the stored conditions and whether the results still support the shelf life or retest period |
| Reason | audit reason | Text, max 2000 | Yes | Recorded in the history |

## Rules and hidden logic

- **Kind**: from the study's state when the page opens, an active study gets an Interim report and a completed or terminated one its Final report; it is kept in a hidden field, so a study closed meanwhile refuses the interim report. From a protocol, a Protocol summary, always of the protocol code's version in force (or its latest approved version), whichever version's page it was written from.
- **Refusals** (shown above the form when the page opens, and again if you write): "A final report is of a closed study. Close the study first."; "The study is closed: write its final report."; "SR-n awaits signature: sign or withdraw it first."; "Choose an approved protocol." (no version of the code was ever approved); "No study of SYN-PROTOCOL has started yet."; a summary holds at most 60 studies; "A reason is required."
- **Content**: read under a lock on the studies, so no result of them changes while it is read. Only reviewed results are reported with their criterion. A reviewed result under an open investigation is reported with its value, no outcome and the investigation named, and is listed as pending with "Under investigation: INV-n". A failure an investigation confirmed is reported as failing even without a reviewed result. A time point accepted on a sample tested with the lot or on external evidence is reported as accepted on it, its criterion being in that evidence. A summary locks and reads at most 61 studies, enough to refuse one of more than 60. The content's SHA-256 is stored with it.
- **Previous report**: the latest signed report of the same study, or the latest signed summary of the protocol code, is named on the new report.
- **Links**: each study the report holds is linked to it, for the study's page and the lot export.
- **Audit**: event `stability_report.written` with your reason. Nothing is signed yet.
- Without a study or protocol in the address you return to the list with "Write a report from a study's page or a protocol's page."

## Related pages

- Stability study
- Stability protocol
- Stability report
- [Stability reports](/stability/reports/)
