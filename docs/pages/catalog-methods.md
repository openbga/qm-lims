---
title: Specifications and methods: Methods
urls: catalog:methods
views: catalog.views.method_list
templates: catalog/method_list.html
models: catalog.Method, catalog.MethodRevision, catalog.ProficiencyParticipation
reviewed: 2026-12-14
summary: Every analytical method, linked to its controlled procedure and suitability evidence. Find a method, see drafts awaiting your approval and how its proficiency testing stands, or start a new one.
---

## Common tasks
### Find a method
1. Type part of a method code or title in [[Search]], then select [[Apply]].
2. Select a method code to open its record.
### Find drafts you can approve
1. In [[Status]], choose [[Awaiting my approval]], then select [[Apply]].
2. Open a method and select [[Review and approve]] beside its draft version.
### Start a new method
1. Select [[New method]]. It shows only to users with the quality role.
2. Enter the method and its draft version 1 on that page.
### See every method again
1. Select [[Clear all]] to remove the search and the status.
## Good to know
- Has approved version means a version was signed, not that one applies today. Open the method to see the version in force.
- Draft pending means at least one draft is waiting to be approved or withdrawn.
- Search covers method codes and titles only.
- Awaiting my approval leaves out drafts you wrote or changed, including setting their suitability evidence, whatever other roles you hold.
- Proficiency testing shows the outcome of the latest reviewed participation, not of the latest planned one.

## Purpose

Lists the analytical methods that tests rely on, each linked to a controlled procedure and suitability evidence.

## Who can use it

- Sign-in required. Viewing requires one of **analyst**, **reviewer**, **quality**, **admin** or **auditor**; others receive 403 Forbidden.
- **admin** without a laboratory role can view everything here but sees no create, edit, approval or signing controls. An administrator who also holds the lab role an action needs gets that action, under the same independence rules.
- **New method**: **quality** role only; hidden for others.

## Layout

- **Section tabs**: Specifications, Methods, Method evidence, Proficiency testing, Materials. These links stay in one row above the header. Scroll sideways when space is limited; the current page is highlighted and brought into view.
- **Header**: title "Specifications and methods" and the **New method** button for quality, with the introduction below.
- **Intro**: "Methods link each test to a controlled procedure and evidence that it is suitable for its intended use."
- **Filter bar**: **Search** (placeholder "Code or title"), **Status** (default "All statuses"), **Apply**, **Clear all** when filtered.
- **Table**: Method (code link with the title under it, sortable), Versions, Status ("Has approved version" or "No approved version", plus "Draft pending"), Proficiency testing (see Fields). **Columns** (beside Rows per page) chooses which columns show and their order, saved for your account; the less important columns give way first when the table does not fit.
- **Footer**: "Showing X–Y of N methods", with "matching filters" when filtered; **Rows per page** (25, 50 or 100) with **Show**; and, when there is more than one page, first, previous, "Page N of M", next and last page buttons.
- **Empty states**: "No methods yet" ("Add the first method and link its controlled procedure and suitability evidence.") with **New method** for quality; "No methods match these filters" ("Change or clear the filters.") with **Clear filters**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New method** | Viewer has the quality role | Quality | Opens the New method form |
| Method code link | Row exists | Any viewer | Opens the method |
| Method header | Always | Any viewer | Toggles code order ascending/descending |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text | No | Case-insensitive contains match on code or title. |
| Status | `MethodRevision.status`, `author` | All statuses, Draft pending, Awaiting my approval | No | Draft pending keeps methods with a draft version; Awaiting my approval keeps those with a draft you may approve (see Rules). |
| Method | `Method.code` | Text | — | Identifier. |
| Title | `Method.title` | Text | — | Method title. |
| Versions | — | Count | — | All versions, any status. |
| Status | `MethodRevision.status` | Computed | — | Whether an approved or draft version exists. |
| Proficiency testing | `ProficiencyParticipation` | Computed | — | The outcome of the latest reviewed participation with "Reviewed <date>"; "Follow-up open" when a participation awaits corrective follow-up; the earliest open participation without a report as "Next due <date>", or "Results overdue" with "Due <date>" once that day has passed; "None recorded" when there is none of these. |

## Rules and hidden logic

- **Reviewed** shows the day of the review in the laboratory’s time zone. **Next due** and **Due** show the date on the participation. All three use the laboratory’s date format.
- **Proficiency testing**: the outcome comes from the participation reviewed most recently (any later state: follow-up open or closed). The due day is the earliest results due day among open participations with no report recorded. Cancelled participations count for none of it.
- **Status filter**: combines with Search; an unknown value lists every method and shows the filter cleared.
- **Awaiting my approval**: methods with at least one draft version you may approve by the person rules of approval: you hold the quality role on an active account, you are not the version's author, and you have no audit event on the draft other than a signature. Setting the suitability evidence, QC checks, resources, calculation, file import or plate count of a draft are such events. Holding several roles never lifts this. Checks that apply to everyone (procedure and suitability linked, the evidence record still approved and suitable, calculation, file import and plate count complete, a later version already approved for the same dates) are not applied here; the approval page shows them. Without the quality role the filter lists nothing. The quality dashboard's "Approvals waiting for me" count opens this filter.
- **Order**: code ascending by default; `sort` accepts code or -code.
- **Paging**: 25 rows per page by default; **Rows per page** (or `per_page`) chooses 25, 50 or 100; other values fall back to 25.
- **Permissions**: read roles checked on the server; New method also enforced on its own page.
- **Not enforced by this page**: "Has approved version" does not mean the version is effective now.

## Related pages

- [Specifications](/catalog/)
- [Materials](/catalog/materials/)
- [Proficiency testing](/catalog/proficiency/)
- New method, Method (record page).
