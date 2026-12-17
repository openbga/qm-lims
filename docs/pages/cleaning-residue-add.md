---
title: Add residue
urls: cleaning:residue_add
views: cleaning.views.residue_add
templates: ops/form.html
models: cleaning.Residue, cleaning.Location, catalog.MethodRevision, core.AuditEvent
reviewed: 2026-12-16
summary: Add a residue tested at a location of a draft plan version, with its method version and acceptance limit as the site approved it. Quality only.
---

## Common tasks

### Add a residue

1. Enter the [[Test code]] and [[Residue]], and choose the [[Kind]].
2. Choose the [[Method version]], the [[Unit]] and the [[Acceptance limit]].
3. Enter the [[Reason]] and select [[Add residue]].

### Leave without saving

1. Select [[Cancel]]. Nothing changes.

## Good to know

- Enter the limit as approved: the system never calculates it.
- A result above the limit fails; a result equal to it passes.
- A microbial count is tested as a whole-number count.

## Purpose

Adds a residue limit to a location of a draft version.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.

## Layout

- **Header**: title "Add residue · LOCATION" and an introduction.
- **Form**: the fields below. Buttons **Cancel** and **Add residue**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Add residue** | Draft | Quality | Adds it; message "Residue CODE added to LOCATION." |
| **Cancel** | Always | Quality | Returns to the version |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Test code | `Residue.code` | Slug, max 60 | Yes | Unique at the location; the test code of its tests |
| Residue | `Residue.name` | Text, max 200 | Yes | What is tested |
| Kind | `Residue.kind` | Product, Cleaning agent, Total organic carbon, Microbial count, Other | Yes | What kind of residue |
| Method version | `Residue.method` | Approved method version in force | Yes | "Choose a method version in force." otherwise |
| Unit | `Residue.unit` | Controlled list | Yes | Unit of the limit and results |
| Acceptance limit | `Residue.limit` | Decimal, at least 0 | Yes | Highest result that passes |
| Reporting decimals | `Residue.reporting_decimals` | Whole number 0 to 6 | No | Results are rounded half up to it; the limit may not have more decimals |
| Expected revision (hidden) | `Version.revision` | Integer | Yes | Revision shown when the page opened; a different current revision gives "Record changed. Reload before saving." |
| Reason | — (audit event reason) | Text, max 2000 | Yes | Why the change is made; stored in the audit event |

## Rules and hidden logic

- **Validation**: "Give the limit with at most N decimals, as it is reported."; "The testing module would hold this residue: ..." when its tests could not be tested as entered (for example a count with a limit that is not a whole number).
- **Audit**: cleaning_version.residue_added; the version's revision advances.

## Related pages

- Cleaning plan version
