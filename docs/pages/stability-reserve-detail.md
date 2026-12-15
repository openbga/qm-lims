---
title: Reserve sample record
urls: stability:reserve_detail
views: stability.views.reserve_detail
templates: ops/record.html
models: stability.ReserveSample, stability.ReserveCustody, stability.ReserveExamination, stability.RetentionObligation, stability.Hold, stability.StorageExcursion, core.ElectronicSignature
reviewed: 2026-12-14
summary: One reserve sample: where it is, what is left against the minimum, its custody and yearly examinations, retention obligations and holds, and what prevents its disposal. Quality signs the disposal.
---

## Common tasks
### Move the reserve or take a quantity from it
1. Select [[Move]] after the reserve is in its new place, or [[Withdraw]] to record a quantity taken. Both show to analysts and quality users.
### Record the yearly examination
1. Select [[Record examination]]. It is the main button when the examination is due within 30 days or overdue.
### Dispose of the reserve
1. Read [[Disposal readiness]]. Select [[Dispose of]] once nothing blocks it. Only quality users see it.
2. Sign with your PIN on that page.
### Print a label for the reserve
1. Select [[Print label]] and print the PDF from the browser. It shows the identifier, material, lot, container, quantity, retention day and storage condition.
### Record a retention obligation or place a hold
1. Open [[More]] and select [[Record retention obligation]] or [[Place hold]]. Both are tied to this reserve.
## Good to know
- What was retained is fixed. Only the revision, the examination plan and the disposal change; moves, withdrawals, examinations, obligations and holds are separate records.
- Left is the quantity retained less every withdrawal. Meets minimum or Below minimum is judged on what is left.
- With no obligation recorded, applicability is unresolved and nothing may be disposed of. Every obligation must clear.
- Evidence of deterioration at an examination places an investigation hold. A disposed reserve takes no new records and shows only [[Print label]].
- [[Storage excursions]] appears only when an excursion that is not withdrawn was at a place the reserve was kept while it was there. It does not block disposal.

## Purpose

A reserve sample with its place, quantity left, custody, visual examinations, retention obligations, holds and what currently prevents disposal. Quality signs the disposal here.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- **Move**, **Withdraw**, **Record examination** and **Record retention obligation**: Analyst and Quality. **Place hold**: Analyst, Reviewer and Quality. **Dispose of** and **Change examination plan**: Quality; the disposal by a quality person who recorded or anchored none of the obligations it relies on. The server checks again.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action button except **Print label**, and the server refuses every other action (403). Admin plus a laboratory role keeps that role's actions; independence rules (no self-review) apply to everyone.
- A disposed reserve shows no action button except **Print label**.

## Layout

- **Header**: breadcrumbs (Reserve samples, this reserve), title "Reserve of <lot number>", identifier, status label (Meets minimum, Below minimum or Disposed of), the muted line "Revision <n>" and the action buttons.
- **Notice**: "Disposed of" (disposal date; nothing more is recorded; custody, examinations, obligations and holds stay as they were) once disposed; otherwise the warning "Visual examination overdue" when the examination was due on an earlier day.
- **Details**: Lot (link); Container; Location (current place, linking to the storage location, or the text recorded); Quantity retained; Withdrawn (only when something was withdrawn); Left; One test set; Multiple of test set left (for example "2.50 (minimum 2.00)"); Retained on; Visual examination ("Every year", or "Not examined yearly: <basis>"); Next examination; Recorded by. Once disposed also Disposed of (time), How and Reference.
- **Custody**: Recorded, Step (Moved or Withdrawn), From (where the reserve was, or "As recorded" for a place recorded as text), To (moves), Quantity and Left (withdrawals), Purpose, Reference, Reason, By. Empty state: "Not moved and nothing withdrawn since it was retained."
- **Visual examinations**: Examined, Finding, Observations, Hold (link), Recorded by. Empty state: "No visual examination recorded." A note says evidence of deterioration places an investigation hold, released by a quality person who did not place it.
- **Retention obligations**: anchor, anchor date, months, retain-through date, basis, status (Cleared or Retained) and a **Set anchor** link. Empty state: "No obligation recorded: applicability is unresolved, so nothing may be disposed of." A note says every obligation computes its own deadline and all must clear.
- **Holds** on this reserve sample: hold (link), kind, state, placed by. Empty state: "No holds on this reserve sample."
- **Disposal readiness**: every current blocking reason, or "Nothing currently blocks disposal. A quality person signs the disposal."; "Disposed of." once disposed.
- **Storage excursions** (only when there is one): Excursion (EXC-n, linking to the record, with what went outside under it), Location, Began, Status. Shows each excursion, not withdrawn, at a place the reserve was kept while it was there.
- **Signatures** and **History**: signatures and audit events of this reserve, its custody records and its examinations; "No signatures yet." / "No history recorded."
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Dispose of** | Retained, nothing blocks disposal, you are Quality | Quality | Opens the signing page |
| "Disposal waits for the retention obligations and holds below." (muted note) | Retained, something blocks disposal, you are Quality | Quality | No button; see Disposal readiness |
| "You recorded or anchored a retention obligation this disposal relies on. Another quality person signs the disposal." (muted note) | Retained, nothing blocks disposal, you recorded or anchored an obligation that applies | Quality | No button; another quality person signs |
| **Record examination** | Retained | Analyst, Quality | Opens the examination form. Main button when the next examination is due within 30 days or overdue |
| **Move** | Retained | Analyst, Quality | Opens the Move form |
| **Withdraw** | Retained | Analyst, Quality | Opens the Withdraw form. For quality users it sits under More when the header already shows three other actions |
| **Print label** | Always | Analyst, reviewer, quality, admin, auditor | Opens the label as a PDF to print: the reserve identifier, material, lot, container, quantity, retention day and the condition of its location. Under More when the page already shows three secondary actions. Changes nothing |
| **Record retention obligation** (under More) | Retained | Analyst, Quality | Opens the obligation form linked to this reserve |
| **Place hold** (under More) | Retained | Analyst, Reviewer, Quality | Opens the hold form linked to this reserve |
| **Change examination plan** (under More) | Retained | Quality | Opens the form that changes whether the reserve is examined yearly |
| **Set anchor** (in the obligations table) | Obligation has no anchor date, reserve retained, and you are Analyst or Quality | Analyst, Quality | Opens the anchor form |

Other roles do not see these controls; the server refuses them with 403.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Lot | `ReserveSample.lot` | Link | — | Opens the lot |
| Container | `ReserveSample.container_description` | Text | — | As retained |
| Location | `ReserveSample.location`, `ReserveCustody.to_location`, `ReserveSample.storage_location` | Link or text | — | Where the latest move took it, else where it was placed; the text recorded for reserves recorded before the register |
| Quantity retained / One test set | `ReserveSample.quantity`, `.test_quantity`, `.quantity_unit` | Decimal with unit | — | Amounts recorded; never changed |
| Withdrawn / Left | `ReserveCustody.quantity` | Decimal with unit | — | Sum of withdrawals; quantity retained less that sum |
| Multiple of test set left | computed | Left / test set, 2 places | — | Shown with the minimum multiple |
| Retained on / Recorded by | `ReserveSample.retained_on`, `.recorded_by` | Date, user | — | Who and when |
| Visual examination | `ReserveSample.examination`, `.examination_basis` | Every year / Not examined yearly, with the reason | — | How the reserve is examined |
| Next examination | computed | Date, with Due or Overdue label | — | Twelve months after the latest examination, or after the day retained; blank when not examined yearly or disposed of |
| Examined | `ReserveExamination.examined_on` | Date | — | Day shown for each entry in Visual examinations |
| Anchor date / Retain through | `RetentionObligation.anchor_date`, `.retain_until` | Dates | — | Each obligation has its own starting day and retention deadline. A dash marks an unknown date |
| Disposed of / How / Reference | `ReserveSample.disposed_at`, `.disposal_method`, `.disposal_reference` | Time, text | — | Shown once disposed |
| Revision | `ReserveSample.revision` | Integer | — | Rises with every custody record, examination and the disposal |

## Rules and hidden logic

- Retention, anchor and examination dates use the laboratory’s date format. Custody entries keep their exact times.
- **Status**: Disposed of once signed; otherwise Meets minimum when what is left is at least the minimum multiple times one test set, else Below minimum. A reserve exactly at the minimum meets it.
- **Next examination**: Due label from 30 days before the date; Overdue since the date has passed. Only retained, yearly-examined reserves have one.
- **Retention**: per obligation, the anchor date plus the stated months. Retained while the anchor is unknown or today is on or before the retain-through date; otherwise Cleared.
- **Obligations shown**: only those linked to this reserve; disposal readiness also counts lot-level obligations of the same lot.
- **Holds**: the table lists holds placed on this reserve; readiness counts active holds on this reserve and active lot-wide holds on the same lot.
- **Disposal readiness**: a blocker for no obligation recorded, each Retained obligation, and each active hold.
- **Disposed reserve**: custody, examination, obligation and hold records are refused ("Reserve sample <id> was disposed of; nothing more is recorded on it."), and the anchor link is hidden.
- **Signatures and audit**: the disposal signs with meaning **disposed** (see the Dispose of page); moves, withdrawals and examinations write audit events but no signature.

## Related pages

- [Storage excursions](/stability/excursions/)
- [Reserve samples](/stability/reserves/)
- [Storage locations](/stability/locations/)
- [Scan](/scan/)
- [Holds](/stability/holds/)
- Lot record (from the Lot link)
- Move, Withdraw, Record examination, Dispose of, Record retention obligation, Set anchor, Place hold (forms opened from here)
