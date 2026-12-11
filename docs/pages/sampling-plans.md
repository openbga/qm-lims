---
title: Sampling: Sampling plans
urls: sampling:plans
views: sampling.views.plan_list
templates: sampling/plan_list.html
models: sampling.SamplingPlan, sampling.SamplingPlanRevision, catalog.Material
reviewed: 2026-12-11
summary: Every sampling plan, one per material and stage. Find a plan, see whether it has an approved version or a draft awaiting your approval, and open it. Quality users can start a new plan here.
---

## Common tasks
### Find a sampling plan
1. Type a code, title or material code in [[Search]], then select [[Apply]].
2. Select a plan code to open it.
### Find drafts you can approve
1. In [[Status]], choose [[Awaiting my approval]], then select [[Apply]].
2. Open a plan and select [[Review and approve]] beside its draft version.
### Start a new sampling plan
1. Select [[New sampling plan]]. Only quality users see it.
### See every plan again
1. Select [[Clear all]] to remove the search and the status.
## Good to know
- "Has approved version" does not mean a version is effective now. Open the plan to see each version's effective period.
- "Draft pending" means a draft version exists. Another quality user must approve it before lots can be sampled against it.
- Awaiting my approval leaves out drafts you wrote or changed, whatever other roles you hold.
- There is one plan per material and stage. A change is a new version of the existing plan.

## Purpose

Lists sampling plans: how many containers and how much material to sample for each material and stage.

## Who can use it

- Sign-in required. Viewing requires one of **analyst**, **reviewer**, **quality**, **admin** or **auditor**; others receive 403 Forbidden.
- **admin** without a laboratory role can view everything here but sees no create, edit, approval or signing controls. An administrator who also holds the lab role an action needs gets that action, under the same independence rules.
- **New sampling plan**: **quality** role only; hidden for others.

## Layout

- **Section tabs**: Lots, Samples, Sampling plans. These links stay in one row above the header. Scroll sideways when space is limited; the current page is highlighted and brought into view.
- **Header**: title "Sampling" and the **New sampling plan** button for quality, with the introduction below.
- **Intro**: "Approved sampling plans state how many containers and how much material to sample for each material and stage."
- **Filter bar**: **Search** (placeholder "Code, title or material"), **Status** (default "All statuses"), **Apply**, **Clear all** when filtered.
- **Table**: Plan (code link with title, sortable), Material (its kind's icon, name and code), Stage, Versions, Status ("Has approved version" or "No approved version", plus "Draft pending"). **Columns** (beside Rows per page) chooses which columns show and their order, saved for your account; the less important columns give way first when the table does not fit.
- **Footer**: "Showing X–Y of N sampling plans", with "matching filters" when filtered; **Rows per page** (25, 50 or 100) with **Show**; and, when there is more than one page, first, previous, "Page N of M", next and last page buttons.
- **Empty states**: "No sampling plans yet" ("Create the plan for a material and stage.") with **New sampling plan** for quality; "No sampling plans match these filters" with **Clear filters**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New sampling plan** | Quality role | Quality | Opens the New sampling plan form |
| Plan code link | Row exists | Any viewer | Opens the plan |
| Plan header | Always | Any viewer | Toggles code order |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text | No | Case-insensitive contains match on code, title or material code. |
| Status | `SamplingPlanRevision.status`, `author` | All statuses, Draft pending, Awaiting my approval | No | Draft pending keeps plans with a draft version; Awaiting my approval keeps those with a draft you may approve (see Rules). |
| Plan | `SamplingPlan.code`, `title` | Text | — | Identifier and title. |
| Material | `Material.code` | Text | — | Material covered. |
| Stage | `SamplingPlan.stage` | Choice label | — | Stage covered. |
| Versions | — | Count | — | All versions, any status. |
| Status | `SamplingPlanRevision.status` | Computed | — | Whether an approved or draft version exists. |

## Rules and hidden logic

- **Status filter**: combines with Search; an unknown value lists every plan and shows the filter cleared.
- **Awaiting my approval**: plans with at least one draft version you may approve by the person rules of approval: you hold the quality role on an active account, you are not the version's author, and you have no audit event on the draft other than a signature. Holding several roles never lifts this. Checks that apply to everyone (the plan's own approval checks, a later version already approved for the same dates) are not applied here; the approval page shows them. Without the quality role the filter lists nothing. The quality dashboard's "Approvals waiting for me" count opens this filter.
- **Order**: code ascending by default; code or -code.
- **Paging**: 25 rows per page by default; **Rows per page** (or `per_page`) chooses 25, 50 or 100; other values fall back to 25.
- **One plan per material and stage** (database constraint).
- **Not enforced by this page**: "Has approved version" does not mean the version is effective now.

## Related pages

- [Lots](/sampling/)
- New sampling plan, Sampling plan (record page).
