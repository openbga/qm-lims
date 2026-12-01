---
title: Conclude excursion investigation
urls: monitoring:investigation_conclude
views: monitoring.views.investigation_conclude
templates: ops/sign.html
models: monitoring.Investigation, monitoring.Covered, monitoring.CoveredTrend, impact.Assessment, core.ElectronicSignature, core.AuditEvent, core.PINCredential
reviewed: 2026-12-01
summary: Sign the conclusion of an excursion investigation as Confirmed or Not confirmed. Quality only, and not whoever recorded its findings or data of a covered sample. The signature freezes it.
---

## Common tasks

### Conclude the investigation

1. Check the excursions and trend alerts covered and the findings shown.
2. Choose the [[Outcome]] and write the [[Conclusion]].
3. Enter your [[Signing username]], a [[Reason for signing]] and your [[Signature PIN]], then select [[Sign and conclude]].

### Find out why you cannot conclude

1. If [[Not permitted]] shows, read the reason and select [[Back to record]].

## Good to know

- Before any PIN is asked, the page says what is missing: findings, an unreviewed covered or counted sample, or an impact assessment not concluded.
- Confirmed also needs actions recorded. That is checked when you sign.
- You cannot conclude an investigation whose findings you recorded, or one covering a sample, or counted by a covered trend alert, whose data you took, logged, recorded or corrected.
- Five wrong PINs in a row lock your PIN for 15 minutes. Failed attempts are recorded.

## Purpose

Signs the conclusion of an open investigation, with meaning **concluded**.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- Refused with a reason, no PIN control and status 403: "EI-n is already concluded.", "You recorded findings of this investigation, or data of a sample it covers; another quality person concludes it." or "Not ready to conclude." followed by what is missing.

## Layout

- Title "Conclude investigation · EI-n". Breadcrumbs (Monitoring, Investigations, EI-n, Conclude investigation), then a signing dialog (a plain card without JavaScript): the investigation and revision, what the signature means, the facts, the signer, the link "Enroll or change your signature PIN", the form, **Cancel** and **Sign and conclude**. Opening the page never signs.
- **Facts**: Excursions covered (count), Trend alerts covered (count), Laboratory and sampling check, Microorganisms identified, Cause, Products and lots affected, Actions, Quality-system reference, Impact assessment.
- **Denied**: a red "Not permitted" notice with the reason and **Back to record**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and conclude** | Not denied | Quality, independent | Signs; message "EI-n concluded."; returns to the investigation |
| **Cancel** | Not denied | Quality | Returns; nothing is signed |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Outcome | `Investigation.outcome` | Confirmed, Not confirmed | Yes | Confirmed: the area or utility was beyond its level or limit, or the adverse trend is real, and the actions say what was done. Not confirmed: the investigation found a sampling or laboratory error that explains the results |
| Conclusion | `conclusion` | Text | Yes | What the investigation concludes about the excursions and trend alerts and the products made meanwhile |
| Signing username | — | Text | Yes | Must equal your own username |
| Reason for signing | audit reason | Text, max 2000 | Yes | Recorded with the signature |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature |
| Expected revision (hidden) | `Investigation.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- Meaning text: "You conclude this excursion investigation with the outcome you choose. Your signature freezes the excursions and trend alerts it covers, the findings and your conclusion."
- **Checks at signing** (again under the impact assessment's lock): the investigation is open; you recorded no findings and no data of a covered sample or of one a covered trend alert counted (403 with the independence reason); "Choose the outcome."; "State the conclusion."; the laboratory check, cause and products and lots affected are recorded; for Confirmed the actions are recorded ("Record the actions taken on a confirmed excursion or trend."); every covered sample, and every sample a covered trend alert counted, is reviewed ("Review the samples first: MS-n."); a named impact assessment is not withdrawn and is concluded. A stale record is refused with "Record changed. Reload and review before signing."
- **Effect**: one transaction stores the outcome, the conclusion, the frozen content (schema `oq.excursion-investigation/2`: each excursion with its point, parameter, reading, level and limits, a "trend_alerts" list with each alert's reading and what each rule found, the samples it counted, and the findings) and its hash and the conclusion time, sets the state to Concluded, raises the revision, and writes audit event `signed.concluded` and an immutable signature bound to the new revision.
- **Result of concluding**: the excursions and trend alerts show as Investigated. Nothing holds or releases a lot.
- **PIN and session**: the usual refusals (no PIN, wrong PIN, lock, different username, expired session); failed attempts are audited though the conclusion is refused.
- **Database guards**: a concluded investigation and its covered excursions and trend alerts can no longer be changed.

## Related pages

- Excursion investigation record
- Record findings
- [Signature PIN](/signature-pin/)
