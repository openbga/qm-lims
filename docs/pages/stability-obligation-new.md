---
title: New retention obligation
urls: stability:obligation_new
views: stability.views.obligation_new
templates: ops/form.html
models: stability.RetentionObligation, core.AuditEvent
reviewed: 2026-12-04
summary: Record one retention obligation for a reserve sample: what starts the clock, the anchor date if known, and how many months to retain it.
---

## Common tasks
### Record a retention obligation
1. Choose the [[Anchor kind]], for example the expiry or shelf-life date.
2. Enter the [[Anchor date]], or leave it blank if it is not yet known.
3. Enter the [[Months retained after the anchor]] and the [[Basis]].
4. Enter a [[Reason]] and select [[Record obligation]].
### Set the anchor later
1. Leave [[Anchor date]] blank. Once the date is known, select [[Set anchor]] on the reserve record.
## Good to know
- Record one obligation for each applicable basis. Each computes its own deadline.
- An unknown anchor keeps the reserve retained until the anchor is set.
- The deadline is the anchor date plus the months, in calendar months.
- An obligation cannot be changed once recorded. Only a missing anchor date can be set, once.
- A reserve sample that was disposed of takes no new obligation.

## Purpose

Record one applicable retention basis for a lot or reserve sample, with its own anchor and retention period. The deadline is the anchor date plus the months.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403.
- Opened with `?reserve=<id>` (from a reserve sample) the obligation is tied to that reserve and its lot; an unknown or malformed reserve returns 404.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority, and independence rules (no self-review) still apply.

## Layout

- Breadcrumbs (Stability and retention, Reserve samples, New retention obligation), title "New retention obligation", introduction "One obligation per applicable retention basis...", the form and a **Cancel** / submit row. With JavaScript the form opens in the shared form dialog over the page it was opened from; the full page stays the fallback.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record obligation** | Always | Analyst or Quality; others receive 403 | Saves, shows "Retention obligation recorded." and returns to the reserve sample record (the reserve list when no reserve was given); domain refusals appear as an error summary and your entries are kept (status 422) |
| **Cancel** | Always | Any | Returns without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Lot | `RetentionObligation.lot` | Any lot except a cancelled one, ordered by number | Yes, but only shown when not opened from a reserve | Reserve-scoped obligations use the reserve's lot |
| Anchor kind | `RetentionObligation.anchor_kind` | Expiry or shelf-life date / Last associated batch distribution / Preparation or record date / Discontinued use | Yes | What starts the clock |
| Anchor date | `RetentionObligation.anchor_date` | Date | No | Leave blank if unknown; set later once on the anchor page |
| Months retained after the anchor | `RetentionObligation.offset_months` | Whole number ≥ 0, months | Yes | Retention period |
| Basis | `RetentionObligation.basis` | Text, max 200 | Yes | Controlled basis confirmed by quality |
| Reason | `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the event |

## Rules and hidden logic

- A lot cancelled as received in error is not offered and is refused: "Lot <number> was cancelled as received in error; it has no material."
- A reserve sample that was disposed of takes no new obligation: "Reserve sample <id> was disposed of; nothing more is recorded on it."
- Obligations are append-only. An unknown anchor keeps the item retained (the disposal gate reports it as a blocker until the anchor is set and its date has passed) and is counted in the overview queue "Retention anchors not yet known".
- Retain-until is the anchor plus the months in calendar months; a day past the end of the target month is clamped to its last day.
- Retention is considered cleared only after the retain-until date has passed.
- When an anchor date is given, the retain-until date must be a representable calendar date; otherwise "The retention date falls outside the supported calendar." appears beside the months and nothing is saved.
- Event `retention.recorded` (includes the computed retain-until date).
- Not enforced by this page: which bases apply to a lot; quality decides and records one obligation per basis.

## Related pages

- [Reserve samples](/stability/reserves/)
- Set retention anchor (plain name: linked from an obligation without an anchor)
