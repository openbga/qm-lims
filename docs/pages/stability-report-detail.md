---
title: Stability report
urls: stability:report_detail, stability:report_pdf
views: stability.report_views.report_detail, stability.report_views.report_pdf
templates: ops/record.html, stability/report_pdf.html
models: stability.StabilityReport, stability.StabilityReportStudy, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-16
summary: One stability report or protocol summary as written: its conclusion and the results, pending time points, missed pulls, investigations, alerts and shelf-life evaluations it froze. Sign, withdraw or print it.
---

## Common tasks

### Check and sign a report

1. Read the [[Conclusion]] and the tables against the record.
2. Select [[Sign]] and sign with your PIN on that page. You cannot sign a report you wrote, or one holding a result you produced data of.

### Print the report

1. Select [[Print PDF]]. The PDF shows the conclusion, the tables and the signature, if any.

### Withdraw a report that will not be signed

1. Open [[More]] and select [[Withdraw]], then give the reason on that page.

## Good to know

- The tables show the record as it stood at Record as of, not as it is now. A result reviewed later appears only in a later report.
- A signed or withdrawn report never changes. To report newer results, write a new report.
- The report holds no lot or study: it does not hold the study or change the lot's status.
- Printing is recorded in the history with the reader's name.

## Purpose

Shows one stability report or protocol summary exactly as written, for checking, signing and printing.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open the report and print it; users without one of these roles receive 403.
- **Sign** and **Withdraw** are shown only to Quality while the report awaits signature. To the author, Sign is replaced by the reason it is refused: "You wrote this report. Another quality person signs it." To anyone who produced data of a result the report holds: "You produced data of a result this report holds. A quality person who did not signs it."

## Layout

- **Header**: identifier (SR-n), title "Interim report · STB-TEST-001" (or "Final report · …", "Protocol summary · Every study of SYN-PROTOCOL"), the state, the content SHA-256 (first 16 characters) and the record revision, and the actions.
- **Notice**: "Awaiting signature" while it awaits signature, or "Withdrawn".
- **Details**: Kind; for a study report the Study, Container closure, Study state and, for a terminated study, the reason it was terminated; for a summary the number of Studies; Protocol (code and version, product); Conclusion; Record as of; Written by; Previous report; Signed.
- **Studies** (summary only): each study with its protocol version, container closure, state and the numbers of results and pending time points.
- **Results · condition** (one table per storage condition, per study in a summary): Time point, Test, Acceptance criterion, Result. A result outside its criterion says "fails". A reviewed result not decided yet shows its value with "Under investigation: INV-n" (amber). A time point accepted on a sample or on external evidence reads "Accepted on sample …" or "Accepted on external evidence: …" with the criterion "In the linked evidence".
- **Not yet tested or reviewed**: each time point or test without a reviewed result and why ("Not pulled yet", "No test assigned", "Not yet reviewed", "Under investigation: INV-n", or "Awaiting acceptance" with what still holds the pull).
- **Missed pulls**, **Investigations**, **Out-of-trend alerts** (with the evaluation covering each, or "No evaluation yet") and **Shelf-life evaluations** concluded with these studies. In a summary the first four of these tables begin with the Study.
- **Signatures** and **History**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Print PDF** | Always | Any reader | Opens the report as a PDF; records `stability_report.printed` |
| **Sign** | Awaiting signature, not the author nor a data author of its results | Quality | Opens the signing page |
| **Withdraw** (More) | Awaiting signature | Quality | Opens the withdrawal page |
| Study, protocol, investigation, shelf-life and previous report links | Always | Any reader | Open those records as they are now |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Kind | `kind` | Choice | — | Interim report, Final report or Protocol summary |
| Conclusion | `conclusion` | Text | — | The author's conclusion |
| Record as of | `content` (as of) | Date and time | — | When the content was read from the record |
| Previous report | `previous` | SR-n | — | The latest signed report of the same study, or summary of the protocol, when this was written |
| Signed | `signed_at` | Date and time | — | When the second quality person signed |
| Content SHA-256 | `content_hash` | Hex | — | SHA-256 of the frozen content; the signature covers it |

## Rules and hidden logic

- **Frozen content**: written once with the report and never worked out again; the database refuses any change to it and any deletion.
- **PDF**: generated on request from the frozen content, with the signature if signed. It names the reader and the time printed. Each print writes audit event `stability_report.printed`.
- Withdrawn reports stay in the list and the record; they are never signed.

## Related pages

- Sign report
- Withdraw report
- Stability study
- Stability protocol
- [Stability reports](/stability/reports/)
