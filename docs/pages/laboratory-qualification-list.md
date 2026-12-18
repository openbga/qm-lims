---
title: Qualifications
urls: laboratory:qualification_list
views: laboratory.views.qualification_list
templates: ops/list.html
models: laboratory.Qualification
reviewed: 2026-12-14
summary: Approved qualification evidence for people and equipment, for performing work, reviewing results, release decisions or issuing certificates, with its dates and approval state. Find a record, or record new evidence for an analyst.
---

## Common tasks
### Find a qualification
1. Type an activity, a username or an asset ID in [[Search]].
2. To narrow by state, choose one in [[Status]], for example [[Awaiting approval]] or [[Expiring within 30 days]].
3. To see only one kind, such as [[Release decisions]], choose it in [[Qualified for]]. To see only your own, choose [[Mine]] in [[Person]].
4. Select [[Apply]], then select an activity to open its record.
### Find the evidence waiting for your approval
1. Choose [[Awaiting my approval, staff and equipment]] in [[Status]] and select [[Apply]].
2. Open a record and select [[Approve]] to sign it. The list leaves out what you may never approve.
### Record evidence for an analyst
1. Select [[New qualification]]. It shows for the analyst, reviewer and quality roles.
2. Fill in the form on that page. A different quality user then approves it.
### Record evidence for equipment
1. Open the [[Equipment]] tab, select the asset, then select [[Record qualification]] on its record.
### See every qualification again
1. Select [[Clear all]] to remove the search and the filters.
## Good to know
- Each kind of qualification counts only for its own work. Performing, reviewing, Release decisions and Issuing certificates do not stand in for each other.
- Group membership alone never qualifies anyone. Only approved evidence counts, and only within its dates.
- Approved, starts and a date means approved but not yet in effect. Expired means approved evidence whose last valid day has passed.
- Awaiting my approval, staff and equipment leaves out evidence you recorded, evidence about you and evidence relying on training you recorded, even when you hold other roles.
- The most recently recorded evidence comes first, although the list has no recorded column.

## Purpose

Approved qualification evidence by activity or method, for people (performing the work, reviewing results, release decisions or issuing certificates) and equipment (intended use). Group membership alone never qualifies anyone.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- Reading is allowed for these roles; **New qualification** is hidden from Admin and Auditor, whom the server also refuses with 403.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action buttons, and the server refuses every action (403). Admin plus a laboratory role keeps that role's actions; independence rules (no self-review) apply to everyone.

## Layout

- **Section tabs**: Overview, Equipment, Calibrations, Qualifications, Training, Reagents and standards, Stock items, Consumables, Contract laboratories, Resource use. These links stay in one row above the header. Scroll sideways when space is limited; the current page is highlighted and brought into view. Anyone who can read Laboratory operations can use every section link.
- **Header**: title and a **New qualification** button for Analyst, Reviewer, Quality. The introduction is below the title and action row.
- **Introduction**: "Approved qualification evidence by activity or method, for performing the work, reviewing its results, or the release decisions and certificates a rule set reserves. Group membership alone never qualifies anyone."
- **Toolbar**: **Search** (activity, the person's username, or the equipment asset ID; case-insensitive "contains") and **Status** (All, Awaiting approval, Awaiting my approval, staff and equipment, Approved, starts later, Approved and effective, Expiring within 30 days, Expired, Revoked) **Qualified for** (All, Performing the work, Reviewing results, Release decisions, Issuing certificates) and **Person** (All, Mine). **Apply** runs the filter; **Clear all** appears when any filter is set. Filters and sort live in the address.
- **Table**: Activity (links to the record), Subject, Type (Person or Equipment), Qualified for (Performing the work, Reviewing results, Release decisions or Issuing certificates; Intended use for equipment), Valid from, Valid until (inclusive), State. Sort by Recorded (newest first by default; there is no Recorded column), Valid until or Activity. Sortable headers toggle ascending/descending.
- **Footer**: "Showing x–y of N", **Rows per page** (25, 50, 100) and a pager.
- **Empty states**: "No records yet" ("Record controlled training evidence for an analyst and activity.", with **New qualification**); "Nothing matches these filters" with **Clear filters**; "These filters cannot be applied" for an invalid filter value.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New qualification** | Your role can create it | Analyst, Reviewer, Quality | Opens the New qualification form |
| **Apply** / **Clear all** | Always / when a filter is set | Any reader | Reloads the list with or without the filter |
| Column headers, pager, **Show** | Always | Any reader | Sorts, pages or changes rows per page over the whole list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Status | — | Choice | No | Awaiting approval and Revoked match the stored state. Awaiting my approval, staff and equipment: awaiting approval and yours to approve, for people and instruments (see Rules and hidden logic). Approved, starts later: approved with Valid from after today. Approved and effective: approved with Valid from today or earlier and Valid until today or later. Expiring: effective, with Valid until from today to 30 days ahead. Expired: approved but past Valid until |
| Person | `Qualification.user` | Choice | No | All (default) or "Mine": only qualifications recorded for you as a person; equipment qualifications are left out |
| Qualified for (filter) | `Qualification.work` | Choice | No | Shows only the chosen kind of qualification. Equipment qualifications count as performing, so "Performing the work" lists them too |
| Qualified for (column) | `Qualification.work` | Label | — | Performing the work, Reviewing results, Release decisions or Issuing certificates for a person; Intended use for equipment |
| Activity / Subject / Type | `Qualification.activity`, `.user`, `.equipment` | Text | — | Subject is the username or the asset ID; Type is Person or Equipment |
| Valid from / Valid until (inclusive) | `Qualification.valid_from`, `.valid_until` | Dates | — | Validity window |
| State | `Qualification.state` | Label | — | Awaiting approval, Approved, "Approved, starts <date>" (approved but Valid from is still in the future, so it does not qualify anyone yet), Expiring soon (amber: effective, last valid day within 30 days, the records the "Expiring within 30 days" filter finds), Expired (approved records past their last day) or Revoked |

## Rules and hidden logic

- The first and last days of validity use the laboratory’s date format. The last day remains inclusive.
- Expired is shown for an approved qualification whose last valid day has passed.
- **Awaiting my approval, staff and equipment** lists the qualifications awaiting approval that you may approve, for people and instruments alike, the same records the quality dashboard counts under Staff and equipment qualifications: none unless your account is active and holds the Quality role. It leaves out evidence you recorded, evidence whose qualified person is you, and evidence relying on a training record you recorded (the approval refuses you: "The recorder and the qualified person cannot approve this qualification." or "You recorded training this qualification relies on; another quality person approves it."). Holding other roles never lifts this. Equipment qualifications are included. Evidence that has expired while waiting, or whose training no longer supports it, still waits and is listed, although its approval is refused for everyone. With Person set to Mine the choice lists nothing, since you never approve your own.
- **Order**: by recorded time, newest first, unless you sort; ties break on record number. Unknown sort keys fall back to the default.
- Effectiveness uses the laboratory-local date: Valid from and Valid until are inclusive days, so an approval is Approved from its Valid from day through its Valid until day.

## Related pages

- [Laboratory operations](/laboratory/)
- Qualification record
