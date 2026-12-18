---
title: Cleaning plan
urls: cleaning:plan_detail
views: cleaning.views.plan_detail
templates: ops/record.html
models: cleaning.Plan, cleaning.Version, cleaning.Location, cleaning.Residue, cleaning.Verification
reviewed: 2026-12-16
summary: One plan: its equipment, the locations and limits in force, its verifications in time order and its versions. Start a verification after a cleaning.
---

## Common tasks

### Start a verification after a cleaning

1. Select [[Start verification]]. It shows for analysts while a version is in force.

### Change the plan

1. Select [[Draft new version]] (quality), or [[Open draft]] when a draft exists.

### Find a past verification

1. Look in the [[Verifications]] section, newest cleaning first.
2. Select its identifier.

## Good to know

- The equipment's verifications are listed in order of the time the cleaning ended.
- A verification after cleaning again shows the failed verification it follows.
- A new version applies only once approved; verifications already started keep their version.

## Purpose

Shows a cleaning verification plan and the verifications of its equipment.

## Who can use it

- Sign-in required. Roles that can open the page: analyst, reviewer, quality, admin and auditor. Others receive 403.
- **Start verification**: analyst. **Draft new version** and **Open draft**: quality.

## Layout

- **Header**: title "Cleaning plan · CODE", state (In force or No approved version) and actions.
- **Details**: Production equipment, Title, Version in force, Clean hold time, Visual inspection, Created by, Created.
- **Locations and limits · vN**: Location, Technique, Residue, Kind, Method version, Limit (when a version is in force).
- **Verifications**: Verification, Cleaning ended, Product and batch, Version, State. Empty: "No verification yet."
- **Versions**: Version, State, Approved, Drafted by.
- **Signatures** and **History**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Start verification** | A version is in force | Analyst | Opens Start verification |
| **Draft new version** | Version in force and no draft | Quality | Opens Draft new version |
| **Open draft** | A draft exists | Quality | Opens the draft version |
| Refusal note | No version in force | All | "No approved version is in force: verifications cannot start." |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Version in force | `Version.version` | Integer | — | Approved and not superseded |
| Limit | `Residue.limit`, `Residue.unit` | Decimal with unit | — | Shown as ≤ limit; a result above it fails |
| State | `Verification.state`, `Verification.outcome` | Choice | — | Open, Met the plan or Did not meet the plan |

## Rules and hidden logic

- **Order**: verifications by the time the cleaning ended, newest first.
- **Permissions**: every action is checked again on the server.

## Related pages

- [Cleaning verification plans](/cleaning/)
- Cleaning plan version
- Start verification
- Cleaning verification
