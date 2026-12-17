---
title: Cleaning plan version
urls: cleaning:version_detail
views: cleaning.views.version_detail
templates: ops/record.html
models: cleaning.Version, cleaning.Location, cleaning.Residue, catalog.MethodRevision
reviewed: 2026-12-16
summary: One version of a cleaning plan: its basis, visual inspection, clean hold time, locations and residue limits. Quality changes a draft here and sends it for approval.
---

## Common tasks

### Add a location and its residues

1. Select [[Add location]].
2. In [[Change locations]], select [[Add residue]] beside the location.

### Remove a location or residue

1. Select [[Remove location]] or [[Remove residue]]. It shows only on a draft.

### Approve the draft

1. Select [[Approve version]]. Another quality person who changed none of the draft signs.

## Good to know

- Only a draft changes. An approved version is never edited: draft a new version from the plan.
- Whoever drafted or changed the draft cannot approve it; the reason shows instead of the button.
- Each residue names a method version in force; the version is frozen on every test.

## Purpose

Shows a plan version and, while it is a draft, lets quality change it.

## Who can use it

- Sign-in required. Roles that can open the page: analyst, reviewer, quality, admin and auditor. Others receive 403.
- Changing and approving: quality, checked again on the server.

## Layout

- **Header**: title "Cleaning plan version · CODE vN", state (Draft, In force or Superseded), revision and actions.
- **Details**: Plan, Production equipment, Basis of the limits, Visual inspection, Clean hold time, Drafted by, Approved, Superseded, Content hash.
- **Locations and limits**: Location, Technique, Residue, Kind, Method version, Limit, and Remove on a draft. Empty: "No location yet."
- **Change locations** (draft, quality): Location, Add residue, Remove location.
- **Signatures** and **History**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Add location** | Draft | Quality | Opens Add location |
| **Change draft** | Draft | Quality | Opens Change draft |
| **Approve version** | Draft, ready and not drafted or changed by you | Quality | Opens the approval signature |
| Refusal note | Draft you cannot approve | Quality | The reason, for example "You drafted or changed this version; another quality person approves it." |
| **Add residue**, **Remove location**, **Remove residue** | Draft | Quality | Open their forms |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Content hash | `Version.content_hash` | SHA-256, first 12 characters | — | Of the content frozen at approval |
| Method version | `Residue.method` | Catalog method version | — | Frozen on each test of the residue |
| Limit | `Residue.limit` | Decimal with unit | — | Highest result that passes |

## Rules and hidden logic

- **Approval readiness**: at least one location, each with a residue, each method version in force; otherwise "Not ready to approve." and the problems.
- **Database**: an approved version, its locations and residues never change.

## Related pages

- Cleaning plan
- Add location
- Add residue
- Remove
- Approve cleaning plan
