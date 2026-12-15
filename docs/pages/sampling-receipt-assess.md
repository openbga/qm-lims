---
title: Assess sample receipt
urls: sampling:receipt_assess
views: sampling.sample_views.receipt_assess
templates: sampling/receipt_assess.html
models: sampling.SampleReceipt, quality.Sample, core.ElectronicSignature, core.PINCredential, core.AuditEvent
reviewed: 2026-12-14
summary: Quality's signed assessment of a sample receipt that found a deviation: accept the sample for testing with the deviation, or reject it. Until it is accepted the sample takes no tests.
---

## Common tasks
### Assess the receipt
1. Read the checks under [[Receipt being assessed]].
2. In [[Decision]] choose [[Accept the sample for testing with the deviation]] or [[Reject the sample]], and say why in [[Assessment]].
3. Enter [[Signing username]] and [[Signature PIN]], then select [[Sign assessment]].
### Resolve a rejected sample
1. Refer a rejected individual container sample to quality. Another sample cannot clear the hold. For a rejected separate sample, use another eligible sample.
## Good to know
- Use each container sample’s label and quantity. Rejection of an individual blocks QC even when enough other containers have been sampled.
- You cannot assess a receipt of a sample you received or sampled, whatever roles you hold. Another quality person signs.
- Accepting lets the sample take its tests. The deviation stays in its record.
- If every sample of the lot is rejected on receipt, the lot cannot be released.
- A decided assessment cannot be changed. Enter your PIN again for every signature.

## Purpose

Independent, signed quality assessment of a sample receipt whose checks found a deviation: the sample is accepted for testing with the deviation, or rejected.

## Who can use it

- Sign-in required. Quality role only; others receive 403.
- An account holding only the Admin role is refused (403). Admin plus the quality role acts with that role only.
- Whoever received the sample, or sampled it or recorded or corrected any of its sampling records, is blocked: the page opens with status 403, shows the reason "You received or sampled this sample; another quality person assesses its receipt." and no form.
- With no receipt you are returned to the sample with "The receipt of <ref> is not recorded." Other refusals also return to the sample with an error: "Only the receipts of samples of quarantined lots are assessed." or "This receipt has already been assessed."
- The signing username you type must equal your signed-in username.

## Layout

- Breadcrumbs (Samples, the sample, Assess receipt). Header line: the status "Awaiting quality assessment", the sample reference and "Receipt revision N".
- **Receipt being assessed**: Lot, Received (time and receiver), Quantity received, Checks on receipt (what was not as expected), Storage condition in transport, Temperature on receipt (when recorded), Observations, Stored in.
- **Sign receipt assessment**: a statement of what your signature records and that the server binds it to receipt revision N+1, "Signer:" with your name and username, and the link **Enroll or change your signature PIN**.
- **Form**: Decision, Assessment, Signing username, Signature PIN; buttons **Cancel** and **Sign assessment**. With JavaScript it opens in the shared form dialog (large).
- **Blocked state**: alert "Not permitted" with the reason and "Independent assessment cannot be bypassed by any role.", plus **Back to <sample>**.
- The receipt time uses the laboratory time zone. Outside UTC, check the offset when the same local time occurs twice.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign assessment** | Not blocked | Quality, not the receiver or an author of the sample's sampling | Verifies your PIN, records the decision and signature, shows "Sample <ref> accepted for testing." or "Sample <ref> rejected." and returns to the sample |
| **Cancel** | Form shown | Quality | Returns to the sample without signing |
| Enroll or change your signature PIN | Form shown | Signer | Opens the Signature PIN page |
| **Back to <sample>** | Blocked | Quality | Returns to the sample |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Decision | `SampleReceipt.status` | Choice: "Accept the sample for testing with the deviation" or "Reject the sample" | Yes | Sets the receipt to Accepted or Rejected |
| Assessment | `AuditEvent.reason` | Text, max 2000 | Yes | Help: "Why the sample is or is not still suitable for its tests." |
| Signing username | — | Text, max 150 | Yes | Must match your signed-in username |
| Signature PIN | — | Password (digits) | Yes | Never stored or logged; re-entered every time |
| Expected revision | `SampleReceipt.revision` | Hidden integer | Yes | Revision shown when the page opened; signing fails if it changed |

## Rules and hidden logic

- **Pending only**, and only for a sample of a lot in Quarantine.
- **Independence**: checked again at signing; the receiver and everyone who sampled, recorded or corrected the sample's sampling are refused with the message above.
- **Stale record**: "Record changed. Reload and review the receipt before signing." if the receipt revision changed.
- **Signature**: meaning is "accepted" or "rejected", bound to the receipt revision after the change. Event `signed.accepted` or `signed.rejected` with your assessment is written in the same transaction as the decision, who decided and when, and the lot's revision rising by 1 so a disposition page prepared earlier goes stale.
- **Effect**: accepted, the sample may take tests and no longer holds the lot. A rejected sample takes no tests. The receipt page identifies each individual container because rejecting it prevents release. Other rejected samples leave the lot on hold when every sample was rejected.
- **PIN and session**: refusals, lockout after repeated failures and audit of failed attempts follow the shared signing rules; failed attempts are recorded even though the assessment is refused.
- A failed submission returns status 422 with the form and error summary.

## Related pages

- Sample record (returned to)
- [Samples](/sampling/samples/)
- [Signature PIN](/signature-pin/)
