---
title: Open Lab Ops nonconformances
urls: impact:lab_ops_open
views: nonconformances.views.lab_ops_open
templates: ops/list.html, ops/_cell.html
models: nonconformances.LabOpsRequest, nonconformances.LabOpsStatus, analytical.Investigation, impact.Assessment
reviewed: 2026-12-14
summary: Follow up on a nonconformance that was still open in Lab Ops when last checked, even though the laboratory has signed the investigation or impact assessment.
---

## Common tasks

### Find a record to follow up

1. Enter its full record number or part of a Lab Ops number in [[Search]].
2. Choose a [[Status]] if you want one stage of work, then select [[Apply]].
3. Select the number under [[Record]] to read the signed conclusion.

### Check progress in Lab Ops

1. Read [[Lab Ops status]] and [[Checked]] together.
2. Select the number under [[Nonconformance]] to open Lab Ops. Sign in there if prompted.

## Good to know

- An investigation or assessment enters this list only after its conclusion and a successful status check. References entered by hand stay on their records.
- A failed check keeps the previous status and time. If you see [[Latest check failed]], check the nonconformance in Lab Ops.
- A successful check showing Closed removes the record from this list and the dashboard count. The signed conclusion stays the same.

## Purpose

Find investigations and impact assessments concluded here whose nonconformance still needs attention in OpenBGA Lab Ops.

## Who can use it

Sign in with the quality or reviewer role. Other roles alone receive 403. The tab and links appear only with a configured connection. Without one the list returns 404 to an authorized reader.

## Layout

- The **Impact assessments** and **Open Lab Ops nonconformances** tabs precede the title and introduction.
- **Search** and **Status** filter a table of records. The conclusion time is the first column to give way on a narrow screen.
- An empty list says “No concluded record has a nonconformance last checked as open.” A search with no results says “Nothing matches these filters”.
- **Columns** and **Rows per page** are beside the page controls.

## Actions

- **Apply** combines the filters. **Clear all** appears for an active filter and returns to the full list.
- Select a record number to open its investigation or assessment. Select a nonconformance number to open the saved Lab Ops link. Access there depends on your Lab Ops account.
- Select **Concluded**, **Nonconformance**, **Lab Ops status** or **Checked** to sort by that column. **Columns** changes the columns and their order for your account. **Rows per page** offers 25, 50 or 100 rows.
- Select **Impact assessments** to return to the assessment register.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, up to 100 characters | No | Part of a Lab Ops number or a complete record number such as INV-123 or IA-45, ignoring case |
| Status | `LabOpsStatus.status` | Choice | No | All by default, or Open, Investigating, Corrective action or Verification |
| Record | `LabOpsRequest.investigation`, `assessment` | Link | — | Laboratory number and record kind |
| Lab Ops status | `LabOpsStatus.status` | Label | — | Last successful check. “Latest check failed” means a later attempt failed. |
| Checked | `LabOpsStatus.checked_at`, `attempted_at` | Date and time | — | Time of that successful check. |
| Nonconformance | `LabOpsRequest.number`, `link` | Link | — | The number returned by Lab Ops |
| Concluded | `Investigation.closed_at`, `Assessment.decided_at` | Date and time | — | When quality signed the conclusion |

## Rules and hidden logic

- The oldest conclusion comes first. Searches, sorting and paging apply across the list. Invalid filters show an error and leave the rows unfiltered.
- Each row is a concluded record with a delivered request for the configured Lab Ops address. The most recent successful status must be Open, Investigating, Corrective action or Verification. Open investigations, open and withdrawn assessments and unchecked requests are excluded.
- The unfiltered list and the quality dashboard use the same count. A scheduled check updates the status. Opening the list makes no request to Lab Ops and records no signature or audit event.
- Status checks leave the signed conclusion, lot export and product review unchanged.

## Related pages

- [Impact assessments](/impact/)
- [Testing investigations](/testing/investigations/)
- [Quality dashboard](/dashboard/quality/) for quality
- Investigation record and impact assessment record
