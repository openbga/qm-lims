---
title: Testing: investigations
urls: analytical:investigation_list
views: analytical.views.investigation_list
templates: analytical/investigation_list.html, includes/section_tabs.html, includes/pagination.html, analytical/_investigation_status.html
models: analytical.Investigation
reviewed: 2026-12-16
summary: Out-of-specification investigations, open ones by default. An open investigation holds the lot, stability pull, reassessment or additional testing until quality signs a conclusion.
---

## Common tasks
### Find an investigation
1. Type a lot number, study identifier or test code in [[Find]].
2. Select [[Apply]], then select an investigation number to open it.
### See closed investigations
1. Choose [[Closed]] or [[All investigations]] in [[Status]], then select [[Apply]].
### Show one phase of the open investigations
1. Choose [[Phase I laboratory]] or [[Phase II full-scale]] in [[Phase]], then select [[Apply]].
### Go back to the open investigations
1. Select [[Clear all]].
### Follow up after a conclusion

1. With the quality or reviewer role and a configured connection, select [[Open Lab Ops nonconformances]].
2. Compare the last status and check time with the work in Lab Ops.

## Good to know
- The list shows only open investigations unless you choose another status. Phase narrows the list further and combines with Status: Closed with a phase shows nothing.
- A submitted out-of-specification result, or an out-of-limit value in a rejected QC batch, opens an investigation automatically.
- An investigation after release holds the reassessment or additional testing. Use the lot number to open the RA or AT record.

## Purpose

List out-of-specification investigations. Until quality signs a conclusion, the affected lot, pull, reassessment or additional testing remains on hold.

## Who can use it

- Sign-in required. Viewing requires **analyst**, **reviewer**, **quality**, **admin** or **auditor**; others receive 403.
- No actions that change data.
- **Admin** and **auditor** see the same list; it has no scientific actions for any role.

## Layout

- The header link **Open Lab Ops nonconformances** appears for quality and reviewers with a configured connection.
- **Section tabs**: **Tests**, **QC batches**, **Investigations**, **Isolates**. These links stay in one row above the header. Scroll sideways when space is limited; the current page is highlighted and brought into view.
- **Header**: title "Testing", followed by the introduction.
- **Filter bar**: **Find**, **Status** (default **Open**), **Phase** (Any phase, Phase I laboratory, Phase II full-scale), **Apply**, and **Clear all** when a search or a phase is entered or Status is not Open; it returns to the open investigations.
- **Table**: Investigation, Status, Lot (with the test and its code under it, and "stability pull <pull>", “reassessment RA-n” or “additional testing AT-n” for those tests), Trigger, Opened. **Columns** (beside Rows per page) chooses which columns show and their order, saved for your account; the less important columns give way first when the table does not fit. Footer: "Showing X–Y of N investigations", with "matching filters" when filtered; **Rows per page** (25, 50 or 100) with **Show**; and, when there is more than one page, first, previous, "Page N of M", next and last page buttons.
- For an investigation of a stability test the Lot column shows the study's lot number as a link to the stability pull. The investigation belongs to the pull, not to the lot.
- **Empty states**: "No open investigations" ("A submitted out-of-specification result opens an investigation automatically.") and "No investigations match" ("Search covers lot numbers, stability study identifiers and test codes.").

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Open Lab Ops nonconformances** | Lab Ops configured | Quality or reviewer | Opens the concluded investigations and assessments whose last check showed an open nonconformance |
| **Apply** / **Clear all** | Always / a search or a phase is entered or Status is not Open | Any viewer | Applies the filter or returns to open investigations |
| Investigation, Lot and Test links | Each row | Any viewer | Open the investigation, the lot's testing page (or the stability pull, the reassessment or the additional testing) or the test |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Find | — | Text | No | Matches lot number, stability study identifier, the lot number of a stability study or of a reassessment or additional testing, or test code (case-insensitive). Placeholder "Lot, study or test code" |
| Status (filter) | `Investigation.phase` | Open, Closed, All investigations | No | Open means not closed |
| Phase (filter) | `Investigation.phase` | Any phase, Phase I laboratory, Phase II full-scale | No | Shows only investigations in that phase; combined with Status. With Status Closed, a phase leaves nothing, as a closed investigation has neither phase. Default: any phase |
| Status (column) | `Investigation.phase`, `outcome` | Text | — | Phase I open · lot held; Phase II open · lot held ("pull held" instead of "lot held" for a stability test, "reassessment held" for a reassessment test, “additional testing held” for a test after release for an event, "verification held" for a cleaning sample's test); Closed · OOS confirmed; Closed · original invalidated |
| Trigger | `Investigation.trigger` | Text | — | Why it was opened |
| Opened | `Investigation.opened_at` | Date and time | — | When it was opened |

## Rules and hidden logic

- **Default**: only open investigations, in any phase; any status value other than open or closed shows all.
- **Phase**: applied together with Status. An unknown phase (like an unknown status) lists every investigation of every status and phase. The quality dashboard counts open investigations of each phase with the same filter, so its counts equal the rows shown here.
- **Order and paging**: newest first; 25 rows per page by default, or 50 or 100 through **Rows per page**.
- Investigations are opened by the system when a submitted result is out of specification or when a rejected QC batch had out-of-limit values.

## Related pages

- [Testing: tests](/testing/)
- [Testing: QC batches](/testing/batches/)
- [Isolates](/testing/isolates/)
- Investigation record, lot testing page.
- [Open Lab Ops nonconformances](/impact/lab-ops/)
