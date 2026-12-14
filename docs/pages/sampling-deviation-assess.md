---
title: Assess sampling deviation
urls: sampling:deviation_assess
views: sampling.views.deviation_assess
templates: sampling/deviation_assess.html, sampling/includes/sources.html
models: sampling.DeviationReview, sampling.SamplingRecord, core.ElectronicSignature, core.PINCredential
reviewed: 2026-12-14
summary: Quality's signed assessment of a sampling deviation: accept the sample as still acceptable evidence, or reject it. Until it is accepted, the deviation blocks QC disposition.
---

## Common tasks
### Assess the deviation
1. Read the record under [[Sampling record being assessed]].
2. In [[Decision]], choose [[Accept the deviation]] or [[Reject the deviation]], and say why in [[Assessment]].
3. Enter [[Signing username]] and [[Signature PIN]], then select [[Sign assessment]].
### Resolve a rejected deviation
1. On the lot's page, an analyst selects [[Correct]] on the record or records a resample with [[Record sampling]].
## Good to know
- For a grouped record, check the individual samples and composite members. Acceptance addresses the deviation only. The lot still needs any missing containers and all their reviewed results.
- You cannot assess a sample you sampled, recorded or corrected, whatever roles you hold.
- Accepting clears the sampling block for this sample. Rejecting keeps the lot blocked until the record is corrected or the material is resampled.
- A decided assessment cannot be changed. A correction that still has a deviation gets a new assessment.
- Only the latest record of a lot in Quarantine can be assessed.

## Purpose

Independent, signed quality assessment of a deviation recorded with a sampling record: accept the sample as still acceptable evidence, or reject it. Until accepted, the deviation blocks QC disposition of the lot.

## Who can use it

- Sign-in required. **quality** role only; others receive 403 Forbidden.
- The **admin** role alone does not grant this page: opening or submitting it returns 403 Forbidden. An administrator who also holds the quality role acts with that role only, with no exception to the independence rules.
- The person who sampled the material, recorded the record or recorded any earlier record it corrects is blocked: the page opens with status 403, shows "You sampled, recorded or corrected this sample; another person must assess." and no form. No role can bypass this.
- With no assessment for the record you are redirected to the lot with the error "This record has no deviation awaiting assessment." Other non-permission blockers also redirect with an error: "Only deviations of quarantined lots can be assessed.", "This deviation has already been assessed." or "This record was corrected; assess the latest record instead."
- The signing username you type must equal your signed-in username.

## Layout

- **Breadcrumbs**: Sampling, lot number, "Assess deviation <sample reference>". Header line: the status "Awaiting quality assessment", the sample reference and "Assessment record revision N".
- **Sampling record being assessed**: Lot, Sampled (time, sampler, location), Plan, "Containers (sampled / required / total)" with container IDs, Amount, Deviation.
- **Sign deviation assessment**: statement that your signature records whether the sample remains acceptable evidence ("Accepting clears the sampling block for this sample; rejecting keeps the lot blocked until the record is corrected or the material is resampled."; it also says the server records the time and binds the signature to assessment revision N+1), "Signer:" with your name and username, and a link "Enroll or change your signature PIN".
- **Form**: Decision, Assessment, Signing username, Signature PIN. Buttons **Cancel** and **Sign assessment**.
- **Blocked state**: alert "Not permitted" with the reason and "Independent assessment cannot be bypassed by any role.", plus a button "Back to <lot number>".
- The sampling time uses the laboratory time zone. Outside UTC, check the offset when the same local time occurs twice.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign assessment** | Not blocked | Quality, not the sampler or a recorder of this record or an earlier record it corrects | Verifies your PIN, records the decision and signature, shows "Deviation for <sample> accepted." or "Deviation for <sample> rejected." and returns to the lot |
| **Cancel** | Form shown | Quality | Returns to the lot without signing |
| Enroll or change your signature PIN | Form shown | Signer | Opens the Signature PIN page |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Decision | — | Choice: "Accept the deviation" or "Reject the deviation" | Yes | The assessment outcome; sets the status to Accepted by quality or Rejected by quality. |
| Assessment | `AuditEvent.reason` | Text, max 2000 | Yes | Help: "Why the sample is or is not still representative." |
| Signing username | — | Text, max 150 | Yes | Must match your signed-in username. |
| Signature PIN | — | Password (digits) | Yes | Never stored or logged; re-entered every time. |
| Expected revision | `DeviationReview.revision` | Hidden integer | Yes | Assessment revision shown when the page opened; signing fails if it changed. |
| Status | `DeviationReview.status` | Awaiting quality assessment, Accepted by quality, Rejected by quality | — | Shown in the header line. |

## Rules and hidden logic

- The decision applies to the current sampling record and all samples on it. A correction creates a separate assessment if a deviation remains.

- **Pending only**: only a pending assessment can be decided. Shown as a redirect when opening the page ("This deviation has already been assessed.") and refused by the server.
- **Latest record only**: "This record was corrected; assess the latest record instead." A corrected (superseded) record cannot be assessed.
- **Lot in Quarantine**: "Only deviations of quarantined lots can be assessed."
- **Independence**: the sampler and everyone who recorded the record or an earlier record in its correction chain are refused again at signing: "You sampled, recorded or corrected this sample; another person must assess." A correction starts from the values it replaces, so earlier correctors count as authors. The **Assess deviation** button on the lot page is hidden for them.
- **Stale record**: "Record changed. Reload and review before signing." if the assessment revision changed.
- **Signature**: meaning is "accepted" or "rejected". It records who, when and the assessment revision it binds to (the revision after the change). Audit event `signed.accepted` or `signed.rejected` with your assessment text is written in the same transaction.
- **Lot revision**: the lot's record revision increases by 1, so a disposition prepared earlier goes stale.
- **Immutable once decided**: a decided assessment cannot be changed or deleted (database trigger), nor can any assessment be deleted. A rejected deviation is resolved by correcting the record (which creates a new pending assessment if it still has a deviation) or by resampling.
- **PIN and session**: "Enroll a signature PIN first." "Signature PIN was not accepted." (5 consecutive failures lock the PIN for 15 minutes: "Signature PIN is temporarily locked.") "Enter your own signing username and PIN." "Session expired. Sign in again before signing." Failed attempts are audited even though the assessment is refused.
- **Failed submission** returns status 422 with the form and error summary.

## Related pages

- Lot requirements and sampling (record page): shows the assessment status and the **Assess deviation** button.
- Correct sampling, Record sampling.
- [Signature PIN](/signature-pin/)
- [Audit trail](/audit/)
