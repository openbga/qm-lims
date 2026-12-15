---
title: Supplier record
urls: suppliers:detail
views: suppliers.views.supplier_detail
templates: suppliers/detail.html
models: suppliers.Supplier, suppliers.SupplierQualification, catalog.Material, quality.LotReceipt, quality.Lot, core.AuditEvent, suppliers.Reconfirmation
reviewed: 2026-12-14
summary: One supplier: who it is, its qualifications, the lots whose current receipt details name it, and its history. Quality users record qualifications here.
---

## Common tasks
### Record a qualification
1. Select [[Record qualification]]. Only quality users see it.
2. Choose the material, then record the evidence on that page. A different quality user approves it.
### Open a qualification
1. Under [[Qualifications]], select the qualification's identifier.
### Assess what a supplier's lots affected
1. Select [[More]] then [[Assess impact]]. Only quality users see it.
2. Set the period on the form that opens; lots received from the supplier in it are found.
### See the lots received from this supplier
1. Under [[Lots received]], select a lot number to open its record.
### Find the next comparison
1. Under [[Certificate reconfirmation]], check [[Next comparison]] and [[Lots counted]]. Select the due lot or the qualification for details.
2. Check [[Last comparison]] for the latest signed outcome.
## Good to know
- A qualification takes effect only where the lot's rule set allows it and through an acceptance signed on the lot.
- Awaiting approval and Revoked qualifications cover nothing. An Expired one still covers lots received within its dates.
- A lot corrected to another supplier leaves this list. The earlier receipt details stay in the lot's receipt history.
- The supplier's code, name and location cannot be edited or deleted.

## Purpose

Shows one supplier's identity, its qualifications, the lots whose current receipt details name it, and the history of the supplier record.

## Who can use it

- Sign-in required. Viewing requires one of **analyst**, **reviewer**, **quality**, **admin** or **auditor**; others receive 403 Forbidden.
- **Record qualification**: **quality** role only; hidden for others, who receive 403 Forbidden if they open that page directly. **admin** without the quality role does not see it.
- The supplier itself is read-only for every role: it has no edit, retire or delete action.

## Layout

- **Breadcrumbs**: Suppliers, supplier code. Title: the supplier code, with the supplier name below it. **Record qualification** button and, under **More**, **Assess impact** for quality.
- **Supplier** card: Code, Name, Location and Created (date, time and time zone, then "by" and the user who added it).
- **Qualifications** card: the text "The register says who a supplier is. A qualification is the signed evidence that the supplier's certificate results can be relied on for one material and the tests it names. It takes effect only where the lot's rule set allows it and through an acceptance signed on the lot.", then a table with Qualification, Material, Tests covered, Valid from, Valid until (inclusive), Evidence and State. Empty: "No qualification is recorded. Results on this supplier's certificates are recorded on each lot and do not stand in for a test."
- **Certificate reconfirmation** lists counts and any hold for each signed interval. The qualification link opens its history. Select a lot to review its evidence.
- **Lots received** card: table with Lot, Status, Material, Supplier lot, Manufacturer lot, Received and Quantity. Footer "Showing X–Y of N lots", **Rows per page** (25, 50 or 100) with **Show**, and first, previous, "Page N of M", next and last page buttons when there is more than one page. Empty: "No lots received from this supplier" ("Lots appear here when their current receipt details name this supplier.").
- **History** card: the audit events of the supplier record, oldest first, each with the event name (`supplier.created`), time, reason and user. "No recorded history." when there are none.
- **Foot line**: the supplier code, then "Viewed" with the time and your name.
- Creation, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record qualification** | Quality role | Quality | Opens Record supplier qualification for this supplier |
| **Assess impact** (under **More**) | Quality role | Quality | Opens New impact assessment with this supplier chosen. Changes nothing on this record |
| Qualification link (SQ-n) | One per qualification | Any viewer | Opens the supplier qualification record |
| Lot number link | One per row | Any viewer | Opens the lot record |
| **Suppliers** (breadcrumb) | Always | Any viewer | Returns to the register |
| **Previous** / **Next** | More than one page of lots | Any viewer | Moves one page |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Code | `Supplier.code` | Text | — | Identifier; also the page title. |
| Name | `Supplier.name` | Text | — | Supplier name. |
| Location | `Supplier.location` | Text | — | Site the material is supplied from. |
| Created | `Supplier.created_at`, `Supplier.created_by` | Date and time; user | — | Full name, or the username when no name is set. |
| Qualification | `SupplierQualification` (SQ-n) | Link | — | Identifier of the qualification; opens its record. |
| Material | `SupplierQualification.material` | "code · name" | — | The one material the qualification covers. |
| Tests covered | `SupplierQualification.test_codes` | "Name (code)", comma separated | — | The tests whose certificate results may be relied on. A code that no specification of the material names any more shows as the code alone. |
| Valid from / Valid until (inclusive) | `SupplierQualification.valid_from`, `valid_until` | Dates | — | A lot is covered when the date it was received lies within them, both days inclusive. |
| Evidence | `SupplierQualification.evidence_ref` | Text | — | Reference of the qualification report, audit report or comparison record. |
| State | `SupplierQualification.state`, `valid_from`, `valid_until` | Label | — | Awaiting approval, Approved, "Approved, starts later", Expiring soon (within 30 days of Valid until), Expired or Revoked. For an approved record the label follows today's date. |
| Lot | `LotReceipt.lot` → `Lot.number` | Link | — | Lot received from this supplier. |
| Status | `Lot.state` | Quarantine, Released, Rejected, Cancelled | — | Current lot status. |
| Material | `Lot.material` | Text | — | Material name as received. |
| Supplier lot | `LotReceipt.supplier_lot` | Text | — | "Not known" when blank. |
| Manufacturer lot | `LotReceipt.manufacturer_lot` | Text | — | "—" when blank. |
| Received | `LotReceipt.received_on` | Date | — | Date received. |
| Quantity | `LotReceipt.quantity`, `LotReceipt.quantity_unit` | Decimal with unit | — | Exact quantity received, without trailing zeros. |
| History entry | `AuditEvent.action`, `occurred_at`, `reason`, `actor` | Text, date and time, user | — | What happened to the supplier record, when, why and by whom. |
| Reconfirmation | `SupplierQualification.initial_lots`, `.every_lots`, `.every_months` | Lots, months | — | Initial and recurring counts covered by the signature. Blank settings show as No interval |
| Next comparison / Last comparison | `Reconfirmation.basis`, `.signed_at`, `.state` | Count, date, lot link, outcome | — | Remaining lots and calendar date where set, the lot due or a later lot after failure, and the most recent signed decision |
| Lots counted / Supplier results on hold | `LotReceipt`, `Reconfirmation.basis` | Lot links and text | — | Current interval through its trigger, and the first held receipt and tests |

## Rules and hidden logic

- **Counting.** Use current receipts within the signed dates, excluding cancelled lots. Order by day received, then time recorded, then receipt ID. Before assignment a matching material code or name counts even if the name is ambiguous. The assignment settles the material.
- **Overlapping qualifications.** The newest recorded approved qualification covering a required test on that day controls it. A qualification counts the lot once if it controls at least one test. A new approval cannot take tests from a comparison that is already due. When a receipt change takes a test out of that count, the system checks which qualification now controls it and whether another comparison is due.
- **Due lot.** Test each required initial lot in full. The first recurring interval starts on the qualification's first day or when the final initial comparison is confirmed. Each later interval starts on the local day of signature. Receipts already on file during the hold do not count again. The lot reaching the count or the first counted lot on or after the calendar anniversary is due, whichever comes first.
- **Consequences.** New proposals and acceptances for the covered tests are blocked for that supplier and material on the due lot and later in receipt order. This applies under every qualification. Earlier acceptances stand. A failed comparison revokes the qualification in the same signature. The hold continues until quality confirms a later fully tested lot. The revoked qualification remains revoked.

- Qualification periods, comparison deadlines and lot receipt dates use the laboratory’s date format. Each period includes its last day.
- **Qualifications listed**: every qualification of this supplier, whatever its state, latest Valid from first; qualifications with the same Valid from are ordered latest recorded first. The list is not paged. A supplier may hold several qualifications, also for one material.
- **What a qualification does**: only a qualification that is signed and not revoked is relied on, only for the material and tests it names and for a lot received within its dates. Awaiting approval and Revoked records cover nothing. An Expired one still covers a lot received within its dates.
- **Lots listed**: one row per lot whose current receipt details name this supplier. A receipt record that a correction replaced is not used, so a lot corrected to another supplier, or to "Made on site", leaves this list. The replaced record stays in the Receipt history on the lot record.
- **Order**: latest date received first; lots received on the same date are ordered latest recorded first.
- **Paging**: 25 lots per page by default; **Rows per page** (or `per_page`) chooses 25, 50 or 100.
- **History**: shows events of the supplier record only. Receipt events of the lots are on each lot record and in the Audit trail. The history of a qualification is on its own record.
- **Immutable**: the code, name and location cannot be edited or deleted (database trigger).
- **Not enforced by this page**: being listed here, or holding a qualification, does not by itself change which tests a lot requires or what its disposition needs. A supplier result stands in for a test only where the lot's rule set allows it and an acceptance is signed on the lot.
- Unknown supplier: 404.

## Related pages

- [Suppliers](/suppliers/)
- Record supplier qualification; Supplier qualification record.
- Lot record (from a lot number).
- [Audit trail](/audit/)
- Supplier comparison on the lot record.
