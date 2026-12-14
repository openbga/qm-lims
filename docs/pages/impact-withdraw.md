---
title: Withdraw impact assessment
urls: impact:withdraw
views: impact.views.assessment_withdraw
templates: ops/sign.html
models: impact.Assessment, impact.Item, stability.Hold, nonconformances.LabOpsRequest, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-14
summary: Quality can sign the withdrawal of an impact assessment started in error. Release any holds placed through it and cancel any undelivered Lab Ops request first.
---

## Common tasks

### Withdraw an assessment started in error

1. Select [[Withdraw]] under [[More]] on the assessment.
2. Enter your [[Signing username]], a [[Reason for signing]] and your [[Signature PIN]], then select [[Sign and withdraw]].

### Withdraw when a hold is active

1. Release the hold on its own page first, signed by a quality person who did not place it.
2. Or conclude the assessment instead.

### Withdraw when a Lab Ops request is waiting

1. If delivery timed out, check Lab Ops first. It may have opened the nonconformance already.
2. On the assessment, select [[More]] then [[Cancel Lab Ops request]].
3. Give a [[Reason for cancellation]] and select [[Cancel Lab Ops request]].
4. Return to [[More]] and select [[Withdraw]].

## Good to know

- For a real problem, complete the assessment and arrange an independent conclusion.
- The assessment and its records stay as they were. They take no more decisions.
- An active hold or an undelivered Lab Ops request must be resolved before you can sign. The page shows [[Not permitted]] without a PIN field.
- If Lab Ops already returned a number, withdrawal keeps the reference. It does not close the nonconformance in Lab Ops.
- Five wrong PINs in a row lock your PIN for 15 minutes. Failed attempts are recorded.

## Purpose

Signs the withdrawal of an open impact assessment with meaning **withdrawn**.

## Who can use it

- Sign-in required. **quality** role only; others, and an account holding only Admin, receive 403.
- Any quality user can withdraw, including the person who started it. Assumption: the code applies no independence rule to withdrawal.
- The page refuses withdrawal with a reason and no PIN control (403) when the assessment has closed, a hold placed through it is active or an uncancelled Lab Ops request has no delivery receipt.

## Layout

- Breadcrumbs (Impact assessments, IA-n, Withdraw), then a signing dialog (a plain card without JavaScript) with the record and revision, the meaning, the cause, period of concern and counts of affected and unaffected records. Up to 30 affected records are listed individually.
- When permitted you see the signer, **Enroll or change your signature PIN**, the form, **Cancel** and **Sign and withdraw**. Otherwise **Not permitted** explains the refusal and **Back to record** returns to the assessment.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and withdraw** | Not denied | Quality | Signs with meaning **withdrawn**; message "IA-n withdrawn; the record is kept."; returns to the record |
| **Cancel** | When permitted | Quality | Returns without signing |
| **Back to record** | When refused | Quality | Returns to the assessment |
| **Enroll or change your signature PIN** | When permitted | Quality | Opens the PIN page |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Assessment, Cause, Period of concern, Records | — | Display | — | What is withdrawn |
| Signing username | — | Text | Yes | Must equal your own username |
| Reason for signing | `Assessment.decision_reason`, audit reason | Text, max 2000 | Yes | Why it was started in error; shown on the record |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature |
| Expected revision (hidden) | `Assessment.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- Meaning text: "You withdraw an impact assessment started in error. It and its records are kept as recorded and take no more decisions."
- At signing the system locks the assessment and checks again that it is open, no hold placed through it is active and no undelivered Lab Ops request remains uncancelled.
- An outstanding request gives the message "Cancel the Lab Ops request before withdrawing this assessment." Cancellation and delivery each change the revision. A stale signing page gives the message "Record changed. Reload and review before signing."
- **Effect**: state Withdrawn, time and reason stored, revision raised, audit event `signed.withdrawn` and an immutable signature. No evidence is frozen.
- **Identity, session and PIN**: as on the conclude page; failed PIN attempts are counted even though the action is rejected.
- **Database guards**: a withdrawn assessment states its reason and can no longer be changed or deleted, nor can its records.
- The assessment changes none of the records it names. A certificate is withdrawn on the certificate's own page.

## Related pages

- Impact assessment record (Cancel returns here)
- Conclude impact assessment
- Hold record (releasing a hold)
- Record or correct the nonconformance of an impact assessment (cancelling a request)
