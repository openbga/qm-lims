---
title: Conclude additional testing
urls: quality:additional_testing_conclude
views: quality.additional_testing_views.additional_testing_conclude
templates: ops/sign.html
models: quality.Reassessment, quality.Lot, analytical.AnalyticalTest, analytical.IsolateIdentification, impact.Assessment, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-15
summary: Independently sign whether the reviewed results agree with those at release. For a difference, link an impact assessment or explain why none is needed.
---

## Common tasks

### Sign an agreement

1. Check the lot, event, sample and each pair of results. For a sample-unit plan, the comparison shows the outcome of each set. Check the numbered readings on the test records before signing.
2. Choose [[Results agree]] and leave both follow-up fields empty.
3. Enter your [[Signing username]], [[Reason for signing]] and [[Signature PIN]]. Select [[Sign and conclude]].

### Record a difference

1. Choose [[Results differ]] after comparing each result with the signed release.
2. Choose an [[Impact assessment]] or fill in [[Why no assessment is needed]].
3. Give the [[Reason for signing]], enter your own username and PIN and select [[Sign and conclude]].

### Find out why you cannot sign

1. Read [[Not permitted]] and select [[Back to record]].
2. Resolve any unfinished testing or ask an independent quality person to sign.

## Good to know

- Opening the testing, producing its data or reviewing a result rules you out as signer, even if you hold several roles.
- A confirmed failure requires [[Results differ]]. A result within its limits can still differ from the one at release.
- Use one follow-up field for a difference. The general reason for signing is required for either outcome.
- The signature does not place a hold, change the release decision or alter any certificate. Assess any effect on use separately.
- Five consecutive wrong PINs lock the PIN for 15 minutes. Failed attempts remain recorded.

## Purpose

Sign an independent comparison with the release results and preserve the evidence for that decision.

## Who can use it

Sign-in and **quality** are required. An involved user or a user opening a closed or unfinished record sees the reason and no PIN control (403). Other roles alone cannot access the form.

## Layout

The signing dialog identifies the AT-n record, revision, meaning, lot, event and sample. Each test code shows the results at release and now. Isolates appear when present. The signer and link for PIN enrolment or change accompany the form. A refusal replaces the form with **Not permitted** and **Back to record**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and conclude** | Open and complete | Independent quality signer | Signs and returns to the additional testing record with “AT-n concluded.” |
| **Cancel** | Form available | Signer | Returns without a signature |
| **Back to record** | Denied | Quality | Returns to the record to check what prevents signing |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Lot, Event, Sample | `Reassessment.lot`, `reason`, `sample_reference`, `origin` | Display | — | Lot and material, reason and event number, sample and origin |
| Test codes, Isolates | `Lot.disposition_evidence`, `AnalyticalTest` | Display | — | Original and current reportable results, with identifications where recorded |
| Comparison with release | `Reassessment.outcome` | Choice | Yes | Results agree or Results differ |
| Impact assessment | `Reassessment.impact_assessment` | Search | For a difference without an explanation | Select an existing assessment that has not been withdrawn |
| Why no assessment is needed | `Reassessment.no_assessment_reason` | Text, max 2000 | For a difference without an assessment | Explain why an impact assessment is unnecessary |
| Signing username | — | Text | Yes | Your own account |
| Reason for signing | `Reassessment.decision_reason` | Text, max 2000 | Yes | Explain your comparison |
| Signature PIN | — | Masked digits | Yes | Re-enter for each signature |
| Expected revision (hidden) | `Reassessment.revision` | Integer | Yes | Record version you checked |

## Rules and hidden logic

- The opener, test data authors including corrected observations and batch QC, investigation authors, isolate or identification recorders, and reviewers of these results cannot sign. This includes anyone who returned a submission for correction or reviewed an identification that was later replaced.
- Complete the selected tests first. Any unresolved result, open investigation, pending identification review or failed evidence check blocks signing. A confirmed failure can only be signed as a difference. Quality judges agreement, including where both results meet the acceptance criterion.
- For a difference, supply exactly one of the two follow-up fields. For agreement leave both empty. A withdrawn assessment cannot be linked. A link records the assessment and revision. It makes no decision on the assessment.
- The server checks role, account, PIN, open state, revision, independence and results again at signing. A changed record requires a fresh review. Invalid entries return the form (422) with the PIN empty. PIN failures are counted and audited even when no decision is saved.
- The signature meaning is `results_compared`. One transaction records the decision, time, reason, comparison evidence, follow-up and participants, advances the revision and saves the signature with `signed.results_compared`. The signed record cannot be changed.
- The lot's use, dates, QC disposition, release results and certificates stay unchanged. The comparison gives no new authority to use the material.

## Related pages

- Additional testing record
- Lot record
- [Signature PIN](/signature-pin/)
