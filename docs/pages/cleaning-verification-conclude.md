---
title: Conclude verification
urls: cleaning:verification_conclude
views: cleaning.views.verification_conclude
templates: ops/sign.html
models: cleaning.Verification, analytical.AnalyticalTest, analytical.Investigation, core.ElectronicSignature, core.AuditEvent, core.PINCredential
reviewed: 2026-12-16
summary: Sign whether a cleaning verification met the plan. Quality only, by a person who did none of its work. It freezes the record and does not release the equipment.
---

## Common tasks

### Conclude the verification

1. Check whether it met the plan in the facts shown.
2. Choose the [[Outcome]] and write the [[Conclusion]].
3. Enter your [[Signing username]], a [[Reason for signing]] and your [[Signature PIN]], then select [[Sign conclusion]].

### Find out why you cannot conclude

1. If [[Not permitted]] shows, read the reason and select [[Back to record]].

## Good to know

- Met the plan is refused while anything fails or is pending; Did not meet the plan is accepted once no work is in progress.
- Starting it, sampling, the visual inspection, recording or reviewing a result or investigating one all bar you from concluding.
- The conclusion does not release the equipment.
- Five wrong PINs in a row lock your PIN for 15 minutes. Failed attempts are recorded.

## Purpose

Signs the conclusion of a cleaning verification.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- A person who did work of the verification sees the reason and no PIN field (403).

## Layout

- **Signature card**: record, revision, meaning, facts: Production equipment, Plan, Cleaning record, Product and batch removed, Met the plan.
- **Form**: Outcome, Conclusion and the signing fields. Button **Sign conclusion**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign conclusion** | Open and you may conclude | Quality | Concludes; message "CV-N concluded." |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Outcome | `Verification.outcome` | Met the plan or Did not meet the plan | Yes | Preselected from the record |
| Conclusion | `Verification.conclusion` | Text | Yes | Whether and why the plan was met |
| Reason for signing | — (signature and audit reason) | Text, max 2000 | Yes | Why you sign |
| Signing username | — | Text | Yes | Must be your own username |
| Signature PIN | — (never stored) | Password | Yes | Re-entered for every signature |
| Expected revision (hidden) | `Verification.revision` | Integer | Yes | Revision shown when the page opened; a different current revision gives "Record changed. Reload before saving." |

## Rules and hidden logic

- **Refusals**: "Work is in progress." with the reasons; "The plan is not met." with the reasons.
- **Signature**: meaning concluded; samples, results, investigations and visual inspection frozen with a SHA-256 digest.
- **Database**: a concluded verification never changes.

## Related pages

- Cleaning verification
