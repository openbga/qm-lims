---
title: Stability reports
urls: stability:report_list
views: stability.report_views.report_list
templates: ops/list.html
models: stability.StabilityReport, stability.StabilityReportStudy
reviewed: 2026-12-16
summary: Every report of a stability study and every summary of a protocol's studies, awaiting signature, signed or withdrawn. Find the reports waiting for your signature.
---

## Common tasks

### Find the reports waiting for your signature

1. Choose [[Awaiting my signature]] in [[Status]], then select [[Apply]].
2. Select a report to open it and sign it there.

### Find a report

1. Type a protocol code, product, study identifier or lot number in [[Search]].
2. To see only reports awaiting signature, signed or withdrawn, choose it in [[Status]], then select [[Apply]].

### Write a new report

1. Open the study (for an interim or final report) or the protocol (for a summary) and select [[Write report]], [[Write final report]] or [[Write summary]] there.

## Good to know

- Reports are written from a study's or a protocol's page; this list has no button to start one.
- Awaiting my signature leaves out the reports you wrote and those holding a result you produced data of: another quality person signs them.
- Each report shows the record as it stood when it was written. It never changes afterwards.
- The newest report comes first.

## Purpose

Lists stability reports: interim and final reports of one study, and protocol summaries of every study of a protocol. Each holds the record as it stood when it was written, with a conclusion signed by a second quality person.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- The list offers no action. Writing, signing and withdrawing are on other pages and need the Quality role.

## Layout

- **Section tabs**: Overview, Protocols, Studies, Pulls, Reserves, Storage, Excursions, Holds, Shelf life, Reports. The current page is highlighted.
- **Header**: title "Reports" and an introduction saying what a report is.
- **Toolbar**: **Search** and **Status** (Awaiting my signature, Awaiting signature, Signed, Withdrawn). **Apply** runs the filter; **Clear all** appears when a filter is set.
- **Table**: Report (identifier, such as SR-1, linking to the report, with its kind under it), Protocol (code, with the product under it), Of (the study and its lot, or the protocol code with "Every study"), State and Written. Sort by Written (newest first by default) or Protocol.
- **Footer**: the count, **Rows per page** and a pager.
- **Empty state**: "Quality writes a report from a study's page and a summary from a protocol's page."

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Report link | Always | Any reader | Opens the report |
| Study or protocol link | Always | Any reader | Opens the study or the protocol |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text | No | Matches the protocol code, the protocol's product, the study identifier or the lot number |
| Status | `state` | Choice | No | Awaiting my signature: awaiting signature and not written by you, for Quality only (empty for other roles). The others filter on the state |
| Report | `id`, `kind` | Text | — | SR-n with Interim report, Final report or Protocol summary |
| State | `state` | Choice | — | Awaiting signature, Signed or Withdrawn |
| Written | `written_at` | Date and time | — | When the report was written |

## Rules and hidden logic

- **Ordering**: newest written first; sorting by Protocol orders by protocol code, then writing time.
- **Awaiting my signature** is the same set the quality dashboard counts under Approvals waiting for me.

## Related pages

- Stability report
- Stability study
- Stability protocol
- [Shelf-life evaluations](/stability/shelf-life/)
