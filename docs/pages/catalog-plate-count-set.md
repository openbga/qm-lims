---
title: Plate count of a method version
urls: catalog:plate_count_set
views: catalog.views.plate_count_set
templates: catalog/form.html
models: catalog.MethodRevision, core.AuditEvent
reviewed: 2026-12-01
summary: Describe how a method version counts colonies on agar plates: the medium, plates at each dilution, colony limit and the incubation temperature and reading window. Only a draft method version can be changed.
---

## Common tasks
### Set the plate count of a draft
1. Name the [[Medium]], the [[Plates at each dilution]] and the [[Colony limit of a plate]].
2. Enter the [[Lowest temperature (°C)]], [[Highest temperature (°C)]], [[Earliest reading (hours)]] and [[Latest reading (hours)]].
3. Give the [[Reason for change]] and select [[Save plate count]]. The method record opens.
### Change an existing plate count
1. Open the page with [[Change plate count]] on the draft. The fields start with the current values.
2. Change what is needed, give the reason and select [[Save plate count]].
## Good to know
- Analysts then record no typed result for tests of this version: they record plates going into the incubator, read them and the system calculates the count.
- The test lines that use this version must be counts in CFU/g or CFU/mL. Approval of the specification refuses others.
- A version with a plate count cannot also have a calculation or a file import; approval refuses it until one is cleared.
- Saving makes you an editor of the draft, so you can no longer approve it.

## Purpose

Sets or replaces the plate count of a draft method version. It is approved and frozen with the version, and every test assigned under that version carries it.

## Who can use it

- Sign-in required. **Quality** role only; others, and an administrator without the quality role, receive 403 Forbidden.
- Only draft versions. Otherwise you are redirected to the method with "The plate count can only be changed on a draft version."

## Layout

- **Breadcrumbs**: Specifications and methods, Methods, method code, "Version N · Plate count". Title: "Plate count ·" and the version.
- **Intro**: "Analysts then record the plates of each result as they go into the incubator, read them within the incubation window and enter each plate's colonies; the system calculates the count. The test lines that use this version must be counts in CFU/g or CFU/mL. Approval checks that the version has no calculation or file import beside it."
- **Form sections**: Plates, Incubation, Change control.
- **Buttons**: **Cancel** and **Save plate count**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Save plate count** | Draft version | Quality | Stores the plate count; shows "Plate count set on <version>." and returns to the method |
| **Cancel** | Always | Quality | Returns to the method |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Medium | `MethodRevision.plate_count` (`medium`) | Text, max 120, no surrounding spaces | Yes | "The agar the colonies grow on, for example casein soya bean digest agar." Shown to analysts with the procedure. |
| Plates at each dilution | `plate_count.plates` | Whole number, 1 to 10 | Yes | "The fewest plates poured or spread at each dilution." |
| Colony limit of a plate | `plate_count.count_limit` | Whole number, 1 to 1000 | Yes | "A dilution is counted only when each of its plates shows fewer colonies than this, for example 250 for bacteria or 50 for yeasts and moulds." |
| Lowest temperature (°C) | `plate_count.temperature_low` | Decimal, 1 decimal place, -20 to 100 | Yes | Lower end of the incubator range, inclusive. |
| Highest temperature (°C) | `plate_count.temperature_high` | Decimal, 1 decimal place, -20 to 100 | Yes | Upper end of the range, inclusive. |
| Earliest reading (hours) | `plate_count.min_hours` | Whole number, 1 to 720 | Yes | "Hours after the plates go into the incubator, for example 72 for 3 days." |
| Latest reading (hours) | `plate_count.max_hours` | Whole number, 1 to 720 | Yes | "Plates not read by then are set aside, for example 120 for 5 days." |
| Reason for change | `AuditEvent.reason` | Text, max 2000 | Yes | Stored in the audit event. |

## Rules and hidden logic

- **Validations** (status 422, nothing saved): "The highest temperature cannot be below the lowest."; "The latest reading cannot come before the earliest."; from the server, "The temperature range runs from its lowest to its highest value, within -20 to 100 °C." and the limits of the whole numbers above; "Only draft revisions can be changed." if the version stopped being a draft meanwhile. This form has no stale-revision check.
- **Approval checks** (method): refusals start with "Plate count:", and include "A version with a plate count has no calculation: the count is calculated from the plates. Clear the calculation or the plate count." and "A version with a plate count has no file import: ... Clear the file import or the plate count." The specification approval refuses a test line of this version that is not a count in CFU/g or CFU/mL.
- **Effect**: the record revision rises by 1 and audit event `method_revision.plate_count_set` keeps the plate count before and after, with your reason. A new version of the method starts with a copy of the latest version's plate count.
- **Immutability**: approval freezes the plate count with the version; tests assigned under it carry it. Results are calculated from the colonies with this count, and submission and review calculate them again.
- Not enforced by this page: whether the medium, limit and window suit the organism counted; they come from the method's procedure.

## Related pages

- Method (record page).
- Clear plate count, Approve method version.
- Plates into the incubator, Read the plates (the test pages that use the plate count).
