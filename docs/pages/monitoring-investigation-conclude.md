---
title: Conclude excursion investigation
urls: monitoring:investigation_conclude
views: monitoring.views.investigation_conclude
templates: ops/sign.html
models: monitoring.Investigation, monitoring.Covered, monitoring.CoveredTrend, monitoring.Isolate, monitoring.Identification, impact.Assessment, core.ElectronicSignature, core.AuditEvent, core.PINCredential
reviewed: 2026-12-02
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

- Before any PIN is asked, the page says what is missing: findings, an unreviewed covered or counted sample, an isolate without a reviewed identification, or an impact assessment not concluded.
- Confirmed also needs actions recorded. That is checked when you sign.
- You cannot conclude an investigation whose findings, sample data, isolates or identifications you recorded, even with the quality role.
- Five wrong PINs in a row lock your PIN for 15 minutes. Failed attempts are recorded.

## Purpose

Signs the conclusion of an open investigation, with meaning **concluded**.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- Refused with a reason, no PIN control and status 403: "EI-n is already concluded.", "You recorded findings of this investigation, or data of a sample it covers; another quality person concludes it." or "Not ready to conclude." followed by what is missing.

## Layout

- Title "Conclude investigation · EI-n". Breadcrumbs (Monitoring, Investigations, EI-n, Conclude investigation), then a signing dialog (a plain card without JavaScript): the investigation and revision, what the signature means, the facts, the signer, the link "Enroll or change your signature PIN", the form, **Cancel** and **Sign and conclude**. Opening the page never signs.
- **Facts**: Excursions covered (count), Trend alerts covered (count), Isolates (each isolate of the samples covered with its current organism, or "not identified yet"; "None" without any), Laboratory and sampling check, Microorganisms identified, Cause, Products and lots affected, Actions, Quality-system reference, Impact assessment.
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
| Isolates (hidden) | — | Digest | Yes | The isolates of the covered samples as the page showed them, each with its current identification and its state |

## Rules and hidden logic

- Meaning text: "You conclude this excursion investigation with the outcome you choose. Your signature freezes the excursions and trend alerts it covers, the identification of the isolates of its samples, the findings and your conclusion."
- **Checks at signing** (again under the lock of the impact assessment, the covered samples and their isolates, so an isolate recorded, identified or reviewed meanwhile waits for the conclusion): the isolates are as the page showed them (a hidden digest of each isolate with its current identification and its state), or signing is refused with "The isolates of the samples changed since the page was opened. Reload and review before signing."; the investigation is open; you recorded no findings, no data of a covered sample or of one a covered trend alert counted, and no isolate or identification of them (403 with the independence reason); "Choose the outcome."; "State the conclusion."; the laboratory check, cause and products and lots affected are recorded; for Confirmed the actions are recorded ("Record the actions taken on a confirmed excursion or trend."); every covered sample, and every sample a covered trend alert counted, is reviewed ("Review the samples first: MS-n."); every isolate of a covered sample has a reviewed current identification ("Record and review the identification of the isolates first: IS-n."); a named impact assessment is not withdrawn and is concluded. A stale record is refused with "Record changed. Reload and review before signing."
- **Effect**: one transaction stores the outcome, the conclusion, the frozen content (schema `oq.excursion-investigation/3`: each excursion with its point, parameter, reading, level and limits, a "trend_alerts" list with each alert's reading and what each rule found and the samples it counted, an "isolates" list with each isolate of the covered samples, its current identification and that identification's hash, and the findings) and its hash and the conclusion time, sets the state to Concluded, raises the revision, and writes audit event `signed.concluded` and an immutable signature bound to the new revision.
- **Result of concluding**: the excursions and trend alerts show as Investigated. Nothing holds or releases a lot.
- **PIN and session**: the usual refusals (no PIN, wrong PIN, lock, different username, expired session); failed attempts are audited though the conclusion is refused.
- **Database guards**: a concluded investigation and its covered excursions and trend alerts can no longer be changed, and the database refuses the conclusion while an isolate of a covered sample, or of a sample a covered trend alert counted, has no reviewed current identification.

## Related pages

- Excursion investigation record
- Record findings
- [Signature PIN](/signature-pin/)
