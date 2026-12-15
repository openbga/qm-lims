---
title: Sign and issue certificate
urls: reporting:issue_sign
views: reporting.views.issue_sign
templates: reporting/sign.html
models: reporting.Report, reporting.ReportVersion, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-15
summary: Sign and issue version 1 of a certificate of analysis, for all of the lot's requirements or one scope, with your PIN. The signature binds the exact evidence you reviewed, and the PDF is stored as issued.
---

## Common tasks
### Issue the certificate
1. Name the customer or consignee in [[Issued to]], or leave it blank for a general certificate.
2. Add [[Remarks on the certificate]] if needed, and give a [[Reason for issuing]].
3. Enter your [[Signing username]] and [[Signature PIN]], then select [[Sign and issue certificate]].
### Leave without signing
1. Select [[Cancel]] to return to the review. Nothing is issued.
### Set up your signature PIN
1. Select [[Enroll or change your signature PIN]] if you have no PIN yet.
## Good to know
- If a rule set reserves certificates, you need its Issuing certificates qualification. Without it you go back to the review before any PIN, and the signature records the qualification relied on.
- The certificate is for the scope you reviewed. One scope's certificate is issued only if every result meets that scope's limits.
- A certificate already issued for this lot and the same Issued to is refused. Amend it instead, unless it was withdrawn: then this issues a new certificate with a new number.
- Remarks are printed on the certificate. The reason for issuing is kept with the signature and the audit trail, not printed.
- An issued version and its PDF never change. A correction is a signed amendment that adds a new version.

## Purpose

Signs and issues version 1 of a certificate of analysis for a released lot, with your signature PIN. The signature binds the exact evidence you reviewed.

## Who can use it

- Sign-in required. Only the **quality** role; others receive 403. **admin** is read-only here: an administrator without the quality role is refused (403) and sees no signing actions; an administrator who also holds the quality role has the quality actions, with the same authorship rule.
- Where a rule set the lot is under reserves certificates (policy key `authorization`, `certificate`), you also need an approved, current Issuing certificates qualification for each activity named. Without it you are turned back before the form, and a direct submission is refused before the PIN is checked (status 403, nothing signed).
- You cannot sign for a lot on which you authored records (lot, sample, result, native analytical records, the lot's expiry and retest dates, or the reassessment that set the retest date in force). You are turned back before the form is shown; a direct submission is still refused (status 403) and nothing is signed.

## Layout

- **Dialog** (a full page without JavaScript): heading "Sign and issue certificate", a statement of what your signature records (the certificate is named "CoA for lot NUMBER, version 1, for all of the lot's requirements" or "..., for scope X"), your name as signer, the link **Enroll or change your signature PIN**, any error summary, the form, and **Sign and issue certificate** / **Cancel**.
- Opening the page never signs. With JavaScript it opens as a modal, focus goes to the PIN (or the error), Escape or **Cancel** leaves without signing.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and issue certificate** | Always | Quality | Creates version 1, its PDF and signature, then opens the certificate record with "<number> version 1 issued." |
| **Cancel** | Always | Quality | Returns to the review page without changes |
| Enrol or change your signature PIN | Always | Any | Opens [Signature PIN](/signature-pin/) |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Issued to | `Report.recipient` | Text, max 160 | No | Customer or consignee named on the certificate; blank means a general one. Spaces around it are trimmed |
| Remarks on the certificate | `ReportVersion.remarks` | Text, max 1000 | No | Printed on the certificate |
| Reason for issuing | `ReportVersion.reason` | Text, max 2000 | Yes | Kept in the audit trail and signature; not printed on a first issue |
| Evidence hash (hidden) | — | SHA-256 | Yes | The evidence you reviewed; must still match |
| Scope (hidden) | `Report.scope` | Text, max 60 | No | The scope the certificate is for; blank means all of the lot's requirements. Taken from the address (`?scope=`) on arrival, then from this field. Fixed with the certificate record and never changed afterwards |
| Signing username | — | Text, max 150 | Yes | Must be your own username |
| Signature PIN | — | Masked digits | Yes | Re-enter for every signing; never refilled after an error |

## Rules and hidden logic

New issues and amendments require approved laboratory details. The signature covers the version reviewed, the manufacturer and batch details available at receipt, any distinct supplier and any recorded date of manufacture. For lots made on site, the laboratory is the manufacturer. Earlier files stay as issued. Anyone who recorded or corrected the receipt, or the production record behind a printed date of manufacture, cannot sign this certificate.

- For a test judged on sample units, check the plan, the numbered results and the overall outcome. The data file keeps the plan and the results in unit order. Earlier issued versions keep their original files.

- Each marked line is reported once with the number of distinct containers with qualifying reviewed results and the largest current total frozen at disposition. The plan minimum and any validated procedure reference appear beside the count. Each review signature identifies its container. The lot record retains each result. For a single scope, every contributing result is judged against that scope before grouping. A scope that lists the test for information shows the count without a conformity claim.

- **Scope**: the blockers and the signed target follow the scope; the evidence hash does not depend on it. A scope the lot does not have is a blocker ("The lot's requirements name no specification for scope X; a certificate for it cannot be issued."), as is any result that does not meet, or cannot be judged against, the scope's specification, or a required test with no result; see Review certificate. Turning back from the form or Cancel returns to the review for the same scope.
- **One scope per recipient**: if a certificate for this lot and this Issued to is already open and not withdrawn, for another scope, it is refused: "CoA-… is already open for this recipient, for scope X. Amend it, or withdraw it before issuing a certificate for scope Y." ("for all of the lot's requirements" names the unscoped one). A certificate for another scope needs another Issued to, or the earlier certificate withdrawn. A record opened for this recipient but never issued (signing failed after it was opened) is opened again for the new scope instead, recorded in its history as `report.scope_changed`.
- **Checked before the form is shown**: when you arrive, the link must carry the current evidence hash, the evidence must have no blockers, you must not be an author on the lot and you must hold any qualification a rule set reserves for certificates. Otherwise you are sent back to the review page with a warning giving the reason: "The evidence changed since you reviewed it. Review it again.", "This certificate cannot be issued: …" followed by the blockers, "You authored records on this lot, so you cannot sign this certificate as issued.", or "Rule set … reserves issuing certificates for people qualified for “…”. You hold no approved, current qualification for it." Everything is checked again when you submit. "Already issued for this recipient" cannot be checked on arrival, because the recipient is entered in the form; submitting refuses it.
- **Draft record**: a submission is first checked (including the scope's blockers), without creating anything, for your role, a reason, your signing username and session, the reviewed evidence (unchanged, no blockers, not authored by you) and your PIN. Only when all of these pass is the certificate record for this lot, recipient and scope created (or reused), with `report.opened`; a withdrawn record is never reused, so issuing again after a withdrawal opens a new record with the next number; everything is then checked again under lock while signing. The record is committed separately, so it stays as "Not issued" only if signing fails after that point (for example the evidence changes in between, or the PDF cannot be rendered). Certificate numbers are `CoA-<lot number>-<n>`, with n counting records for the lot, withdrawn ones included. The lot must be released: "A certificate needs a lot with a signed QC disposition."
- **Qualification relied on**: when you hold the qualification, the dialog states "This signature relies on your qualification QUAL-3, for issuing certificates in “CERT-TEST” (Rule set RS-TEST v1), and records it." It is frozen in the version's snapshot and shown on the certificate version as "Signed under". It is checked again under the locks, after the authorship check. The PDF and the certificate data are unchanged by it.
- **Checks under lock at signing**: this record and the lot are locked; evidence is collected again and must equal the hash you reviewed ("The evidence changed since you reviewed it. Review again."); all blockers are re-evaluated ("Certificate cannot be issued:" plus reasons), including, for lots released through native testing, that the requirement assignment signed with the QC disposition can still be resolved and verified; you must not be an author ("You cannot issue a certificate for records you authored."); a certificate already issued for this lot and recipient is refused ("This certificate is already issued; amend it instead.").
- **Dates**: the blockers re-evaluated under lock include the date blockers (the lot's use ended with a reassessment, expired, retest date in force reached, dates not those the release froze), with their messages as on Review certificate; the dates printed are part of the evidence hash you reviewed.
- **Atomic**: the PDF is rendered, the version stored, the signature (meaning `issued`) and audit event `signed.issued` written together. A rendering failure ("The certificate could not be rendered: …") or any other failure leaves no version, signature or audit event of the issue.
- **Credentials**: a wrong PIN or username is refused ("Signature PIN was not accepted.", "Enter your own signing username and PIN."); failed PIN attempts are counted and audited even though signing is rejected, and repeated failures lock the PIN.
- **Time**: the issue time printed on the certificate is the server's signing time, identical to the signature's.
- **Immutable**: the issued version, its PDF bytes and hashes cannot be changed or deleted.
- Invalid form input is returned with errors and your entries (except the PIN), status 422.

## Related pages

- [Issuing laboratory](/reports/issuer/)

- Review certificate (where you come from), the certificate record.
- [Signature PIN](/signature-pin/)
