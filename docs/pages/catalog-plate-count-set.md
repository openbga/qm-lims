---
title: Plate count of a method version
urls: catalog:plate_count_set
views: catalog.views.plate_count_set
templates: catalog/form.html
models: catalog.MethodRevision, core.AuditEvent
reviewed: 2026-12-03
summary: Describe how a method version counts: colonies on agar plates (harmonised rule or weighted mean) or a most probable number from tubes, with the medium, plates or tubes at each dilution and the reading window. Drafts only.
---

## Common tasks
### Set the plate count of a draft
1. Name the [[Medium]] and the [[Plates or tubes at each dilution]], then choose [[How the count is calculated]].
2. On plates, enter the [[Colony limit of a plate]] (harmonised rule) or the [[Fewest colonies counted]] and [[Most colonies counted]] (weighted mean). A most probable number needs neither.
3. Enter the [[Lowest temperature (°C)]], [[Highest temperature (°C)]], [[Earliest reading (hours)]] and [[Latest reading (hours)]].
4. Give the [[Reason for change]] and select [[Save plate count]]. The method record opens.
### Change an existing plate count
1. Open the page with [[Change plate count]] on the draft. The fields start with the current values.
2. Change what is needed, give the reason and select [[Save plate count]].
## Good to know
- The harmonised rule uses one dilution, the weighted mean the plates in range of every dilution, and a most probable number tubes read as positive or negative. Unused rule fields are not saved.
- The weighted mean follows the FDA manual (BAM ch. 3, 2026). With no plate in range and none too crowded, the count is estimated: "est. N" through review and certificates.
- Test lines that use this version must be counts in CFU/g or CFU/mL, or numeric in MPN/g or MPN/mL for a most probable number. Approval of the specification refuses others.
- A version with a plate count cannot also have a calculation or a file import; approval refuses it until one is cleared.
- Saving makes you an editor of the draft, so you can no longer approve it.

## Purpose

Sets or replaces the plate count of a draft method version: colonies counted on agar plates, or a most probable number read from tubes. It is approved and frozen with the version, and every test assigned under that version carries it.

## Who can use it

- Sign-in required. **Quality** role only; others, and an administrator without the quality role, receive 403 Forbidden.
- Only draft versions. Otherwise you are redirected to the method with "The plate count can only be changed on a draft version."

## Layout

- **Breadcrumbs**: Specifications and methods, Methods, method code, "Version N · Plate count". Title: "Plate count ·" and the version.
- **Intro**: "Analysts then record the plates of each result as they go into the incubator, read them within the incubation window and enter each plate's colonies; the system calculates the count by the rule chosen here. For a most probable number they record tubes instead and enter the positive tubes of each dilution. The test lines that use this version must be counts in CFU/g or CFU/mL, or numeric in MPN/g or MPN/mL for a most probable number. Approval checks that the version has no calculation or file import beside it."
- **Form sections**: Plates or tubes, Calculation, Harmonised rule, Weighted mean of food methods, Incubation, Change control.
- **Buttons**: **Cancel** and **Save plate count**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Save plate count** | Draft version | Quality | Stores the plate count; shows "Plate count set on <version>." and returns to the method |
| **Cancel** | Always | Quality | Returns to the method |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Medium | `MethodRevision.plate_count` (`medium`) | Text, max 120, no surrounding spaces | Yes | "The agar the colonies grow on, for example casein soya bean digest agar, or the broth of the tubes of a most probable number." Shown to analysts with the procedure. |
| Plates or tubes at each dilution | `plate_count.plates` | Whole number, 1 to 10 | Yes | "The fewest plates poured or spread at each dilution or, for a most probable number, the fewest tubes inoculated (3, 5 or 10 in the published tables)." |
| How the count is calculated | `plate_count.rule` | Choice | Yes | "Harmonised pharmacopoeial rule: the mean of the plates of the dilution showing the most colonies below the colony limit, rounded half up" (default; stored as `oq.plate-count/1`), "Weighted mean of food methods: the colonies of every plate in the counting range over the product they received, rounded to two significant figures" (`oq.plate-count/2`) or "Most probable number: tubes at serial dilutions, each read as positive or negative, and the concentration that makes that outcome most likely, rounded to two significant figures" (`oq.plate-count/2`, rule `mpn`). |
| Colony limit of a plate | `plate_count.count_limit` | Whole number, 1 to 1000 | With the harmonised rule | "A dilution is counted only when each of its plates shows fewer colonies than this, for example 250 for bacteria or 50 for yeasts and moulds." |
| Fewest colonies counted | `plate_count.count_low` | Whole number, 1 to 999 | With the weighted mean | "The lower end of the counting range, included: 15 in the aerobic plate count of the FDA Bacteriological Analytical Manual (2026), 25 or 30 in other methods. A count from plates below it is estimated." |
| Most colonies counted | `plate_count.count_high` | Whole number, 2 to 1000 | With the weighted mean | "The upper end of the counting range, included, for example 300 or 250. A plate with more is too crowded to count." |
| Lowest temperature (°C) | `plate_count.temperature_low` | Decimal, 1 decimal place, -20 to 100 | Yes | Lower end of the incubator range, inclusive. |
| Highest temperature (°C) | `plate_count.temperature_high` | Decimal, 1 decimal place, -20 to 100 | Yes | Upper end of the range, inclusive. |
| Earliest reading (hours) | `plate_count.min_hours` | Whole number, 1 to 720 | Yes | "Hours after the plates or tubes go into the incubator, for example 72 for 3 days." |
| Latest reading (hours) | `plate_count.max_hours` | Whole number, 1 to 720 | Yes | "Plates or tubes not read by then are set aside, for example 120 for 5 days." |
| Reason for change | `AuditEvent.reason` | Text, max 2000 | Yes | Stored in the audit event. |

## Rules and hidden logic

- **Validations** (status 422, nothing saved): "Required by this calculation." on the field the chosen rule needs and left empty (a most probable number needs no colony field); "The most colonies counted must be above the fewest."; "The highest temperature cannot be below the lowest."; "The latest reading cannot come before the earliest."; from the server, "The temperature range runs from its lowest to its highest value, within -20 to 100 °C.", "Choose how the count is calculated." and the limits of the whole numbers above (for a most probable number "Tubes at each dilution must be a whole number from 1 to 10."); "Only draft revisions can be changed." if the version stopped being a draft meanwhile. This form has no stale-revision check.
- **Fields of other rules**: only the fields of the chosen rule are saved; a most probable number keeps neither the colony limit nor the counting range.
- **Approval checks** (method): refusals start with "Plate count:", and include "A version with a plate count has no calculation: the count is calculated from the plates. Clear the calculation or the plate count." and "A version with a plate count has no file import: ... Clear the file import or the plate count." The specification approval refuses a test line of this version that is not a count in CFU/g or CFU/mL, or, for a most probable number, not numeric in MPN/g or MPN/mL.
- **Calculations**: the harmonised rule counts a dilution when each plate shows fewer colonies than the limit and uses the one with the most colonies. The weighted mean adds the colonies of every plate in the counting range, of any dilution, and divides by the product those plates received (volume on each plate ÷ its factor), rounded to two significant figures by the third digit; below 100 the count stays whole. Plates outside the range are kept but unused while any plate is in range. The most probable number is the concentration that makes the positive tubes seen at each dilution most likely, rounded half up to two significant figures; no positive tube gives "<" the MPN of one positive tube, and every tube positive gives no count. Each MPN keeps approximate 95 % confidence limits and the rarity index of its outcome.
- **Effect**: the record revision rises by 1 and audit event `method_revision.plate_count_set` keeps the plate count before and after, with your reason. A new version of the method starts with a copy of the latest version's plate count.
- **Immutability**: approval freezes the plate count with the version; tests assigned under it carry it. Results are calculated from the colonies or positive tubes with this count, and submission and review calculate them again.
- Not enforced by this page: whether the medium, limit, number of tubes and window suit the organism counted; they come from the method's procedure.

## Related pages

- Method (record page).
- Clear plate count, Approve method version.
- Plates or tubes into the incubator, Read the plates or tubes (the test pages that use the plate count).
