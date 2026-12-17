---
title: Cleaning verifications
urls: cleaning:verification_list
views: cleaning.views.verification_list
templates: ops/list.html
models: cleaning.Verification, cleaning.Plan
reviewed: 2026-12-16
summary: Every cleaning verification with its equipment, when the cleaning ended, the product removed and whether it met the plan.
---

## Common tasks

### Find a verification

1. Type a plan, equipment, cleaning record, product or batch in [[Search]].
2. Select the verification's identifier.

### See the open verifications

1. Choose [[Open]] in [[Status]].

## Good to know

- Start a verification from its plan's page.
- A verification after cleaning again shows the failed one it follows.
- Met the plan does not release the equipment.

## Purpose

Lists every cleaning verification.

## Who can use it

- Sign-in required. Roles that can open the page: analyst, reviewer, quality, admin and auditor. Others receive 403.

## Layout

- **Header**: title "Cleaning verifications" and an introduction.
- **Tabs**: Plans, Verifications.
- **Toolbar**: Search and Status.
- **Table**: Verification, Equipment, Cleaning ended, Product removed, Cleaning record, State. Empty: "No cleaning verification yet. Start one from a plan."

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Verification identifier | Always | All readers | Opens the verification |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, max 100 | No | Plan code, equipment, cleaning record, product or batch |
| Status | `Verification.state`, `Verification.outcome` | All, Open, Met the plan, Did not meet the plan | No | Filters the list |

## Rules and hidden logic

- **Order**: newest cleaning first by default; sortable by Equipment and Cleaning ended. Server-side paging.

## Related pages

- [Cleaning verification plans](/cleaning/)
- Cleaning verification
