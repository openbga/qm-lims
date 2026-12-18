---
title: Do not confirm certificate
urls: suppliers:do_not_confirm
views: suppliers.comparison_views.decide
templates: ops/sign.html
models: suppliers.Reconfirmation, suppliers.SupplierQualification, quality.Lot, quality.LotReceipt, quality.SupplierCertificate, quality.SupplierCertificateResult, analytical.AnalyticalTest, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-14
summary: Sign that the certificate cannot be confirmed and keep supplier reliance on hold.
---

## Common tasks
### Check the evidence
1. Compare the [[Lot]], [[Supplier]], [[Material]] and [[Covered tests]] with the records you intend to sign.
2. For each sample check the [[Supplier result]], [[Laboratory result]] and [[Specification]]. Follow the site procedure to judge agreement.
### Record the discrepancy
1. Check the qualification that this signature will revoke.
2. Enter [[Signing username]], [[Reason for signing]] and [[Signature PIN]].
3. Select [[Sign as not confirmed]].
### Return to the lot without signing
1. Select [[Cancel]] or, if signing is refused, [[Back to record]].

## Good to know
- You cannot sign if you recorded or corrected the receipt or certificate, worked on a compared result or reviewed it. Extra roles do not change this.
- [[Lab minus supplier]] needs two exact numbers in the same unit. An estimated result keeps its “est.” label. The software sets no tolerance.
- Earlier acceptances stay on file. Open the qualification to see which results need assessment.
- The hold continues until quality confirms a later fully tested lot. A new qualification alone cannot clear it.

## Purpose

Record that the comparison does not confirm the certificate. Revoke the controlling qualification and require a confirmed comparison on a later lot.

## Who can use it

Signed-in Quality staff only. Everyone else receives 403. A quality signer must be independent of the receipt, certificate, laboratory data and reviews. The page shows the refusal and **Back to record** without a PIN field when the comparison cannot be signed.

## Layout

The lot record opens a signing dialog, or a signing page without JavaScript. The record number and revision, consequences, lot and qualification facts and one comparison per covered result precede the signer and signature controls.

## Actions

| Action | Result |
|---|---|
| **Sign as not confirmed** | Signs **Not confirmed** with the stated reason and returns to the lot with "Certificate not confirmed. The hold continues." |
| **Enroll or change your signature PIN** | Opens PIN management without signing |
| **Cancel** or Escape | Leaves the signing dialog without a decision |
| **Back to record** | Returns to the lot when signing is refused |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Record and revision | `Reconfirmation.id`, `.revision` | Identifier, integer | — | The comparison due |
| Lot / Lot revision | `Lot.number`, `.revision` | Text, integer | — | The current record |
| Supplier / Material / Qualification / Covered tests | `SupplierQualification` | Text | — | The signed scope |
| Reason for comparison | `Reconfirmation.trigger` | Label | — | Initial testing, lot or month interval, or a later lot after a failed comparison |
| Test and sample / Specification | `AnalyticalTest.test_code`, `.sample`, `.requirement` | Text | — | Sample and approved criterion for this test |
| Certificate / Supplier result | `SupplierCertificate`, `SupplierCertificateResult` | Text with unit where applicable | — | Certificate number, document reference, stated result and whether it meets the specification |
| Laboratory result | `AnalyticalTest.reportable_display`, `.conforms` | Text with unit where applicable | — | Reviewed result, whether it meets the specification, test ID, revision and reviewer |
| Lab minus supplier | — | Decimal in the result unit | — | Exact difference. Estimates, results given as limits, qualitative results and different units show "Not comparable numerically". |
| Signing username | — | Text | Yes | Your own username |
| Reason for signing | `Reconfirmation.reason` | Text up to 2,000 characters | Yes | Why the evidence supports your decision |
| Signature PIN | — | Masked | Yes | Re-enter it for this signature |
| Expected revision and basis (hidden) | `Reconfirmation.revision`, `.evidence` | Integer and hash | Yes | Detect changes since you opened the comparison |

## Rules and hidden logic

- The lot must belong to the supplier and assigned material and be due. A recovery comparison must follow the unsuccessful lot in receipt order. The same lot cannot be compared twice for a qualification.
- Each covered test needs one current supplier result against the current requirement and independently reviewed in-house laboratory results. A withdrawn certificate, a missing sample result or a changed requirement prevents signing.
- If the assigned requirements call for individual container tests, check the plan count and all individual results for each covered marked test. A supplementary blend cannot replace an individual. Other covered tests use the eligible lot result.
- The person who recorded the lot or any receipt details, recorded any version of a compared certificate, generated compared data or reviewed a compared test cannot sign.
- Signing checks current access, username, PIN, receipt order, lot, certificate records, test revisions and review signatures. A changed record requires a fresh review. A wrong PIN counts toward lockout even when signing fails. Form errors return 422.
- The signature with meaning `supplier_not_confirmed`, the audit event `signed.supplier_not_confirmed` and the comparison at revision 2 commit together. The evidence is retained even if a certificate is corrected later.
- If the qualification was approved it becomes Revoked in this signature, with audit event `supplier_qualification.revoked`. Another comparison becomes due on a later fully tested lot. Its confirmation can lift the hold but leaves the qualification revoked.
- The decision does not sign a disposition, change a prior acceptance or alter an issued certificate.

## Related pages

- Lot record and supplier qualification record.
- [Suppliers](/suppliers/)
