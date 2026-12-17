---
title: Cleaning verification plans
urls: cleaning:plan_list
views: cleaning.views.plan_list
templates: ops/list.html
models: cleaning.Plan, cleaning.Version, cleaning.Verification
reviewed: 2026-12-16
summary: Every cleaning verification plan with its production equipment, the version in force and any draft. Open a plan to start a verification; quality creates plans.
---

## Common tasks

### Find a plan

1. Type a plan code, equipment identifier or title in [[Search]].
2. Select the plan code to open it.

### Create a plan

1. Select [[New cleaning plan]]. It shows for the quality role only.

### See every verification

1. Select the [[Verifications]] tab.

## Good to know

- A plan names production equipment by its identifier in the site's systems. It is not added to the laboratory's equipment register.
- A plan without an approved version shows No approved version: no verification can start under it.
- Limits are entered as the site approved them. The system never calculates a residue limit.

## Purpose

Lists the cleaning verification plans of production equipment and leads to each plan, its versions and its verifications.

## Who can use it

- Sign-in required. Roles that can open the page: analyst, reviewer, quality, admin and auditor. Others receive 403.
- **New cleaning plan** shows for the quality role only.

## Layout

- **Header**: title "Cleaning verification plans", an introduction and, for quality, **New cleaning plan**.
- **Tabs**: Plans, Verifications.
- **Toolbar**: Search.
- **Table**: Plan (code, title under it), Equipment, In force (version), Draft (version), Last cleaning. Empty state: "No cleaning verification plan yet."

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New cleaning plan** | Quality role | Quality | Opens New cleaning verification plan |
| Plan code | Always | All readers | Opens the plan |
| Version links | A version exists | All readers | Opens the version |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, max 100 | No | Matches plan code, equipment or title, ignoring case |
| Plan | `Plan.code`, `Plan.title` | Text | — | The plan's code and what it covers |
| Equipment | `Plan.equipment` | Text | — | Production equipment identifier in the site's systems |
| In force | `Version.version` | Integer | — | The approved version not superseded, or No approved version |
| Draft | `Version.version` | Integer | — | The draft version, if any |
| Last cleaning | `Verification.cleaned_at` | Date and time | — | When the latest verified cleaning ended |

## Rules and hidden logic

- **Order**: by plan code by default; sortable by Plan, Equipment and Last cleaning. Server-side paging.
- **Permissions**: reading needs one of the reader roles; creating needs quality and is checked again on the server.

## Related pages

- [Cleaning verifications](/cleaning/verifications/)
- New cleaning verification plan
- Cleaning plan (a record)
