---
title: Sign stability report
urls: stability:report_sign
views: stability.report_views.report_sign
templates: ops/sign.html
models: stability.StabilityReport, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-16
summary: Sign a stability report or protocol summary written by another quality person, with your PIN. Your signature covers what it holds as written. Quality only.
---

## Common tasks

### Sign the report

1. Check the report and its [[Conclusion]] against the record.
2. Enter the [[Reason for signing]], your [[Signing username]] and your [[Signature PIN]].
3. Select [[Sign report]]. You return to the report, now Signed.

### Turn down a report that is wrong

1. Select [[Cancel]] and do not sign.
2. On the report, open [[More]] and select [[Withdraw]] with the reason. A new report can then be written.

## Good to know

- You cannot sign a report you wrote, or one holding a result you recorded or submitted, whatever roles you hold. Reviewing a result or accepting a pull does not count.
- Your signature covers the report as written. Results reviewed since are not in it.
- If the report changed since you opened the page, the signature is refused. Reload and check it again.
- A wrong PIN is recorded, and repeated wrong PINs lock signing.

## Purpose

The second quality person approves the report and its conclusion with an electronic signature.

## Who can use it

- Sign-in required. **quality** role only; others receive 403.
- The author sees "You wrote this report. Another quality person signs it." and no PIN control (403). A data author of a result it holds sees "You produced data of a result this report holds. A quality person who did not signs it." (403). A report that is signed or withdrawn shows "SR-n is signed: it no longer changes." or "SR-n is withdrawn: it no longer changes."

## Layout

- Breadcrumbs (Stability and retention, Reports, SR-n, Sign), title "Sign report · SR-n", what the signature means, the facts (Report, Conclusion, Written by, Content SHA-256), the signing form, **Cancel** and **Sign report**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign report** | Awaiting signature, not the author nor a data author of its results | Quality | Signs; message "SR-n signed."; returns to the report |
| **Cancel** | Always | Quality | Returns to the report |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Signing username | — | Text | Yes | Must be your own account |
| Reason for signing | signature reason | Text, max 2000 | Yes | Recorded with the signature |
| Signature PIN | — | Secret | Yes | Re-entered for every signature; never stored or shown |
| Expected revision (hidden) | `revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Signature**: meaning `approved`. The state becomes Signed, the signing time is stored and the revision rises, together with the signature and its audit event, in one transaction.
- **Independence**: neither the author of the report nor anyone who produced data of a result it holds can sign it, checked again under the record lock.
- **Stale page**: a revision that changed since the page opened refuses the signature.
- **PIN**: a wrong PIN writes `signature.denied` and counts towards the lock even though the report is not signed.

## Related pages

- Stability report
- [Stability reports](/stability/reports/)
