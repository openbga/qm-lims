---
title: Record or correct production facts
urls: stability:production
views: stability.programme_views.production
templates: ops/form.html
models: stability.ProductionFacts, stability.Protocol, quality.Lot, catalog.Material, sampling.LotAssignment, core.AuditEvent
reviewed: 2026-12-14
summary: Record when a lot was made and the primary packaging types it was filled into. Quality can add or correct this evidence even after release.
---

## Common tasks

### Place a lot in its manufacture year

1. Check the lot number and material against the manufacturing record.
2. Enter the [[Year of manufacture]] or the [[Date of manufacture]]. Select every applicable type under [[Primary packaging types]].
3. Enter the record reference or other [[Basis]] and the [[Reason]] for this entry.
4. Select [[Record production facts]]. Check the saved entry on the lot record.

### Correct a production record

1. Compare the existing values with the manufacturing record for this lot.
2. Correct the year or date, packaging and basis as needed. If you enter both a year and a date they must agree.
3. Explain the change in [[Reason]] and select [[Correct production facts]].
4. Recheck the affected yearly counts. The previous entry stays in the history.

## Good to know

- The receipt date cannot establish the manufacture year.
- The packaging list includes types on earlier approved versions for this material.
- After a correction, studies that began before the recorded date or year of manufacture no longer count. The lot decision, certificate and pull schedule stay as they were.
- If somebody else saves first, reload the lot and check their entry before trying again.

## Purpose

Place a lot in the annual stability programmes for its material using the recorded manufacturing evidence.

## Who can use it

Sign-in and the quality role are required. Other roles, including administrator alone, receive 403 on open or submit. Anyone who can read the lot can read its saved production history.

## Layout

The form identifies the lot and current material. A correction starts with the latest values unless the assigned material changed. In that case check every value afresh. The shared form dialog has a full-page fallback.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Record production facts | No previous entry | Quality | Appends the first entry and returns to the lot |
| Correct production facts | A previous entry exists | Quality | Appends a linked correction and returns to the lot |
| Cancel | Always | Quality | Returns without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Year of manufacture | `ProductionFacts.year` | Whole year, 1 to the current local year | Unless a date is given | Enter the year when the exact date is unknown |
| Date of manufacture | `ProductionFacts.manufactured_on` | Local date through today | Unless a year is given | Supplies the year when omitted |
| Primary packaging types | `ProductionFacts.packaging` | Checkboxes | At least one | Every approved type the lot was filled into |
| Basis | `ProductionFacts.basis` | Text, up to 500 characters | Yes | Evidence such as the batch record reference |
| Reason | `ProductionFacts.reason` | Text, up to 2,000 characters | Yes | Why the entry is made or corrected |
| Current lot revision and prior entry | `Lot.revision`, `ProductionFacts.corrects` | Hidden identifiers | Automatic | Prevent a stale save |

## Rules and hidden logic

- The current requirements assignment names the material. For a never-assigned lot the received name or code must identify exactly one catalog material. Without a match to an approved programme, the form returns to the lot with a message.
- Packaging comes from approved and superseded protocols naming this material. Drafts and withdrawn versions supply no choices. A correction must change at least one fact or the basis.
- The latest entry takes effect. A conflicting assignment or stale entry is refused. Validation errors keep the form open with status 422. The earlier records, person and time remain available after a correction.
- This action is unsigned. The entry and the audit event `stability.production_recorded` or `stability.production_corrected` commit together with the reason. A later record of production retires an earlier confirmation of none for the same material, year and packaging.
- All lot states allow a record. Rejected and cancelled lots never become candidates.

## Related pages

- [Stability and retention](/stability/)
- [Lots](/lots/)
- The lot record, protocol and yearly line that led here
