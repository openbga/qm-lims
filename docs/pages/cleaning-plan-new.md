---
title: New cleaning verification plan
urls: cleaning:plan_new
views: cleaning.views.plan_new
templates: ops/form.html
models: cleaning.Plan, cleaning.Version, core.AuditEvent
reviewed: 2026-12-16
summary: Create a cleaning verification plan for one piece or train of production equipment, with its first version as a draft. Quality only.
---

## Common tasks

### Create a plan

1. Enter the [[Plan code]], [[Production equipment]] and [[Title]].
2. Enter the [[Basis of the limits]], the [[Visual inspection]] and any [[Clean hold time (hours)]].
3. Enter the [[Reason]] and select [[Create plan]]. The draft version 1 opens.

### Leave without saving

1. Select [[Cancel]]. Nothing changes.

## Good to know

- The plan code cannot be changed later.
- The plan starts as a draft: add its locations and residues, then another quality person approves it.
- The equipment is named as in the site's systems and is not added to the laboratory's equipment register.

## Purpose

Creates a cleaning verification plan and its first draft version.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.

## Layout

- **Header**: title "New cleaning verification plan" and an introduction.
- **Form**: the fields below. Buttons **Cancel** (to the plan list) and **Create plan**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Create plan** | Always | Quality | Creates the plan and draft version 1; message "CODE created with draft version 1."; opens the draft |
| **Cancel** | Always | Quality | Returns to the plan list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Plan code | `Plan.code` | Letters, digits, dots, hyphens, underscores; max 60 | Yes | Unique, ignoring case: "A plan has this code." |
| Production equipment | `Plan.equipment` | Text, max 120 | Yes | Identifier in the site's systems |
| Title | `Plan.title` | Text, max 200 | Yes | What the plan covers |
| Basis of the limits | `Version.basis` | Text | Yes | The cleaning validation or procedure the locations and limits come from |
| Visual inspection | `Version.visual_inspection` | Text | Yes | What the visual inspection checks and what passes |
| Clean hold time (hours) | `Version.clean_hold_hours` | Whole number, 1 to 8760 | No | Longest time from the end of cleaning to sampling |
| Reason | — (audit event reason) | Text, max 2000 | Yes | Why the change is made; stored in the audit event |

## Rules and hidden logic

- **Audit**: events cleaning_plan.created and cleaning_version.drafted.
- **Permissions**: the quality role is checked again on the server.

## Related pages

- [Cleaning verification plans](/cleaning/)
- Cleaning plan version (the draft that opens)
