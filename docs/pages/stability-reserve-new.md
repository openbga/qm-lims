---
title: New reserve sample
urls: stability:reserve_new
views: stability.views.reserve_new
templates: ops/form.html
models: stability.ReserveSample, stability.StorageLocation, core.AuditEvent
reviewed: 2026-12-04
summary: Record an identified reserve sample of a lot, with where it is kept, its quantity, one test set, the minimum multiple to keep and how it is examined. What was retained cannot be changed afterwards.
---

## Common tasks
### Record a reserve sample
1. Enter the [[Identifier]], choose the [[Lot]], enter the [[Container description]] and choose the [[Storage location]] from the register.
2. Enter the [[Quantity]], the [[Test quantity]] for one complete test set, and the [[Quantity unit]].
3. Check [[Minimum multiple]], enter [[Retained on]], and choose [[Every year]] or [[Not examined yearly]] in [[Visual examination]]. For the latter give [[Why it is not examined yearly]].
4. Enter a [[Reason]] and select [[Record reserve sample]].
### Record its retention obligations
1. On the reserve record that opens, select [[Record retention obligation]] for each retention basis that applies.
## Good to know
- What was retained cannot be edited after you save. Moves and withdrawals are recorded afterwards as its custody.
- Only storage locations in use are offered. If the place is missing, record it first under Storage.
- A quantity below the minimum is accepted, and the reserve is then labeled Below minimum.
- The prefilled multiple of 2 reflects researched drug and supplement rules. The quality owner confirms what applies.

## Purpose

Record an identified reserve sample, where it is kept and how it is examined. What was retained is fixed once recorded.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority, and independence rules (no self-review) still apply.

## Layout

- Breadcrumbs (Reserve samples, New reserve sample), title, the introduction ("What was retained cannot be changed once recorded; moves and withdrawals are recorded as its custody. The minimum multiple is prefilled from the researched drug and supplement rules; the quality owner confirms what applies."), the form and a **Cancel** / submit row. With JavaScript the form opens in the shared form dialog over the page it was opened from; the full page stays the fallback.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record reserve sample** | Always | Analyst or Quality; others receive 403 | Saves, shows "Reserve sample recorded. Record its retention obligations." and opens the reserve record; refusals appear as an error summary and your entries are kept (status 422) |
| **Cancel** | Always | Any | Returns without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Identifier | `ReserveSample.identifier` | Text, max 60, unique | Yes | Reserve ID; a duplicate is refused |
| Lot | `ReserveSample.lot` | Any lot except a cancelled one, listed by lot number | Yes | Lot retained. Rejected lots are offered |
| Container description | `ReserveSample.container_description` | Text, max 200 | Yes | Packaging as retained (for example full marketed package) |
| Storage location | `ReserveSample.location` | Choice of storage locations in use, shown as "code · name (condition)" | Yes | Where the reserve is placed; help text "Where the reserve sample is kept, from the register." |
| Quantity / Test quantity / Quantity unit | `ReserveSample.quantity`, `.test_quantity`, `.quantity_unit` | Decimal ≥ 0 (14 digits, 4 places); test quantity > 0; unit text max 20 | Yes | Retained amount; amount needed for one complete set of required tests; shared unit |
| Minimum multiple | `ReserveSample.minimum_multiple` | Decimal ≥ 0 (5 digits, 2 places), default 2 | Yes | Prefilled from the researched drug and supplement rules; the quality owner confirms what applies |
| Retained on | `ReserveSample.retained_on` | Date | Yes | Date retained |
| Visual examination | `ReserveSample.examination` | Radio: Every year / Not examined yearly | Yes | Whether it is examined every year (default Every year) |
| Why it is not examined yearly | `ReserveSample.examination_basis` | Text, max 200 | Only for Not examined yearly | Cleared when Every year is chosen |
| Reason | `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the event |

## Rules and hidden logic

- Quantity below the minimum multiple of the test quantity is not blocked; the reserve is then labelled "Below minimum" on the list and record. Event `reserve.recorded` stores whether it meets the minimum.
- A lot cancelled as received in error is not offered and is refused: "Lot <number> was cancelled as received in error; it has no material."
- What was retained cannot be edited afterwards; only its revision and its disposal change. Custody, examinations, retention obligations and holds are recorded separately.
- **Examination**: Not examined yearly without a basis is refused with "Say why this reserve sample is not examined yearly."; a reserve examined yearly stores no basis. The first examination is due a year after Retained on. Quality can change the plan later from the reserve's record.
- **Location**: the chosen location must still be in use ("Storage location <code> is retired.").
- Not enforced by this page: whether 2 is the right multiple for a given product; Quality confirms.

## Related pages

- [Reserve samples](/stability/reserves/)
- Reserve record (opened after saving)
- [Storage locations](/stability/locations/)
