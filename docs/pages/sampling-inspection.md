---
title: Select inspection
urls: sampling:inspection
views: sampling.views.inspection
templates: sampling/inspection.html
models: quality.Lot, quality.LotReceipt, sampling.LotAssignment, catalog.SpecificationRevision, catalog.InspectionDecision, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-14
summary: Quality confirms that the receipt covers the entire inspection lot and selects normal, tightened or reduced inspection for each listed test before testing starts.
---

## Common tasks

### Check the population
1. Under [[Confirm the inspection lot]], compare the document, source and item count with the original receipt.
2. Follow the lot number to review the receipt if anything is unclear.
3. Leave the lot on hold if the shipment is partial or its population is uncertain.

### Select the plan for this lot
1. Check the procedure and level on each test. Use [[Last selection in series]] to find the preceding decision and review the site's evidence.
2. Choose the severity for each test and confirm [[I confirm the receipt covers the whole inspection lot]].
3. Fill in [[Site record supporting the selection]] and [[Reason for the inspection selection]].
4. Re-enter your [[Signing username]] and [[Signature PIN]]. Select [[Sign inspection selection]].

## Good to know

- The site procedure governs switching. The form shows the previous selection without suggesting a severity.
- Item counts determine the band. Container counts, weights and volumes cannot be used.
- Another quality person must decide conflicting requirements and sign QC disposition.
- If a series advances while you review, open the selection again and check the new preceding decision.

## Purpose

Bind the approved inspection plans of the applicable specifications to one quarantined lot before testing. The signature confirms the whole population and the severity for each outstanding test.

## Who can use it

Sign in with the quality role. Other roles alone receive 403. A person who recorded any of this lot's data, including receipt details or an earlier inspection, sees a refusal and no signing form (403). Holding multiple roles does not waive independence.

## Layout

The header shows the hold, lot number and revision. **Confirm the inspection lot** shows the material, stage, source and receipt details. Each test shows its applicable band, previous selection and three approved alternatives. The signature card identifies the signer and resulting lot revision.

## Actions

- The lot number opens the receipt on the lot record. Each specification link opens the approved version. A previous lot number opens its requirements and sampling record.
- **Sign inspection selection** signs all listed selections and assigns the approved requirements. The lot returns to its sampling page. Conflicts between specifications keep the lot on hold.
- **Enroll or change your signature PIN** opens PIN management. **Cancel** or the back link returns to sampling without changing anything.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Material, stage and lot | `LotAssignment.material`, `stage`, `lot` | Reference | — | Identifies the held assignment. |
| Received and receipt | `LotReceipt.quantity`, `containers`, `received_on`, `shipment_ref` | Whole items, containers, date, document | — | Current receipt and supporting document. |
| Source, manufacturer and examination | `LotReceipt` | Receipt details | — | Origin, supplier and lot numbers where present, manufacturer, location, examination and notes. |
| Test and procedure | `SpecificationRevision.approved_content` | Reference | — | Test, scope, procedure version and inspection level. |
| Lot size and alternatives | `SpecificationRevision.approved_content` | Whole items and counts | — | Inclusive bounds and the sample sizes, acceptance and rejection numbers of each approved plan. |
| Last selection in series | `InspectionDecision.previous` | Reference | — | Last signed selection for this source, specification version and test, or the first-selection notice. |
| Inspection for each test and scope | `InspectionDecision.severity` | Choice | Yes | Normal, tightened or reduced. No default. |
| I confirm the receipt covers the whole inspection lot | `InspectionDecision.receipt`, `population` | Confirmation | Yes | Attests the entire population in the selected receipt. |
| Site record supporting the selection | `InspectionDecision.evidence` | Text, 240 characters | Yes | Identifies the site's review, including earlier outcomes and any switch. |
| Reason for the inspection selection | `InspectionDecision.reason` | Text, 2000 characters | Yes | Explain the selection for every listed test. |
| Signing username | — | Text, 150 characters | Yes | Must match the signed-in account. |
| Signature PIN | — | Masked digits | Yes | Re-enter on each attempt. |
| Expected revision and basis (hidden) | `Lot.revision` and — | Integer and fingerprint | Yes | Rejects a changed lot, receipt, series, assignment or applicable version. |

## Rules and hidden logic

A hold before testing, a complete receipt in whole units and an approved band covering the count are required. Each specification version fixes the material, stage, scope and inspection level. The series groups signed decisions by that version, test and source, including supplier, manufacturer and location where stated. Sequence follows signing order. The site reviews which prior results count and when to switch, stop or restart.

The service rechecks authority and all versions when signing. It records each `lot.inspection_selected` event and decision, increments the lot revision once, signs with meaning `inspection_selected`, and records either `lot.requirements_assigned` or `lot.requirements_held` together. A failed signature commits no selection. Failed PIN attempts still count.

Neither later selections nor new approvals alter the frozen plan. A receipt correction requires reassignment before testing. Once testing starts, a signed replacement can reconcile a corrected receipt only while the population and source still match. A changed basis holds the inspection and release. Existing submissions can still be reviewed and failures investigated under their original requirements. No further inspection, retest or repeat can start while held.

## Related pages

[Sampling](/sampling/), the lot's requirements and sampling, the lot record, the approved specification version, Decide conflicting requirements and Replace requirements.
