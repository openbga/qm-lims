---
title: Testing: QC batches
urls: analytical:batch_list
views: analytical.views.batch_list
templates: analytical/batch_list.html, includes/section_tabs.html, includes/pagination.html, analytical/_qc_status.html
models: analytical.QCBatch
reviewed: 2026-12-02
summary: QC batches: analytical runs of one method revision with their QC checks. Find a batch and see its QC status, or start a new batch.
---

## Common tasks
### Find a QC batch
1. Type a batch number or method code in [[Find]].
2. To narrow the list, choose a state in [[Status]], such as [[QC failed]].
3. Select [[Apply]], then select a batch number to open it.
### Start a new QC batch
1. Select [[New QC batch]]. Only analysts see it.
2. Enter the batch number and choose the method revision on that page.
### See every batch again
1. Select [[Clear all]] to remove the search and the status.
## Good to know
- Tests in a batch can be submitted and reviewed only while the batch is open and shows QC passed.
- QC status comes from the current QC results: one failing check makes it QC failed, and a check not yet recorded makes it QC incomplete.
- A rejected batch shows Rejected, whatever its QC results.

## Purpose

List QC batches: analytical runs for one method revision with their QC checks. Tests are submitted only when batch QC passes.

## Who can use it

- Sign-in required. Viewing requires **analyst**, **reviewer**, **quality**, **admin** or **auditor**; others receive 403.
- **New QC batch**: shown to users holding the analyst role only.
- **Admin** alone is a read role: the list shows no **New QC batch** button. Admin together with **analyst** sees it.

## Layout

- **Section tabs**: **Tests**, **QC batches**, **Investigations**, **Isolates**. These links stay in one row above the header. Scroll sideways when space is limited; the current page is highlighted and brought into view.
- **Header**: title "Testing" and the **New QC batch** button for analysts, with the introduction below.
- **Filter bar**: **Find**, **Status** (default "All batches"), **Apply**, **Clear all** when filtered.
- **Table**: Batch (with the method code and revision under it), QC status, Created, Created by. **Columns** (beside Rows per page) chooses which columns show and their order, saved for your account; the less important columns give way first when the table does not fit. Footer: "Showing X–Y of N batches", with "matching filters" when filtered; **Rows per page** (25, 50 or 100) with **Show**; and, when there is more than one page, first, previous, "Page N of M", next and last page buttons.
- **Empty states**: "No QC batches yet" (with **New QC batch** for analysts) and "No batches match these filters".

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New QC batch** | User holds analyst | Analyst | Opens the New QC batch form |
| **Apply** / **Clear all** | Always / filtered | Any viewer | Applies or removes filters |
| Batch number link | Each row | Any viewer | Opens the batch |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Find | — | Text | No | Matches batch number or method code (case-insensitive) |
| Status | `QCBatch.state`; QC status from the current QC results | All batches, Open, Rejected, QC failed, QC incomplete | No | Open and Rejected filter by batch state; QC failed and QC incomplete list the open batches whose QC status (as in the QC status column) is failed or incomplete |
| QC status | `QCBatch.state` plus current QC results | QC passed, QC failed, QC incomplete, Rejected | — | Rejected batches show "Rejected"; otherwise derived from the method's QC checks |
| Method | `QCBatch.method_code`, `method` | "code rev. N" | — | Method revision frozen into the batch |
| Created / Created by | `QCBatch.created_at`, `created_by` | Date and time, user | — | Who created the batch and when |

## Rules and hidden logic

- **QC status**: Failed if any current check is outside its limits; Incomplete if any check has no current result (and none failed); otherwise Passed.
- **Order and paging**: newest first; 25 rows per page by default, or 50 or 100 through **Rows per page**.
- **Unknown status value** is treated as All batches.

## Related pages

- [Testing: tests](/testing/)
- [Investigations](/testing/investigations/)
- [Isolates](/testing/isolates/)
- New QC batch, QC batch record.
