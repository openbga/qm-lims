---
title: Approve cleaning plan
urls: cleaning:version_approve
views: cleaning.views.version_approve
templates: ops/sign.html
models: cleaning.Version, cleaning.Residue, core.ElectronicSignature, core.AuditEvent, core.PINCredential
reviewed: 2026-12-16
summary: Sign the approval of a draft cleaning plan version. Quality only, never the person who drafted or changed it. Verifications started from then on use it.
---

## Common tasks

### Approve the version

1. Check the basis, visual inspection, hold time and each residue's method and limit.
2. Enter your [[Signing username]], a [[Reason for signing]] and your [[Signature PIN]].
3. Select [[Sign and approve]].

### Find out why you cannot approve

1. If [[Not permitted]] shows, read the reason and select [[Back to record]].

## Good to know

- The version in force until now is marked Superseded; verifications started under it keep it.
- You cannot approve a draft you drafted or changed, even holding several roles.
- Every method version named must be in force when you sign.
- Five wrong PINs in a row lock your PIN for 15 minutes. Failed attempts are recorded.

## Purpose

Signs the approval of a draft plan version.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- A person who drafted or changed the draft sees the reason and no PIN field (403).

## Layout

- **Signature card**: record, revision, what the signature means, and facts: Plan, Production equipment, Basis, Visual inspection, Clean hold time, one line per residue.
- **Form**: the signing fields. Buttons **Cancel** and **Sign and approve**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and approve** | Draft you may approve | Quality | Approves; message "CODE vN approved." |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason for signing | — (signature and audit reason) | Text, max 2000 | Yes | Why you sign |
| Signing username | — | Text | Yes | Must be your own username |
| Signature PIN | — (never stored) | Password | Yes | Re-entered for every signature |
| Expected revision (hidden) | `Version.revision` | Integer | Yes | Revision shown when the page opened; a different current revision gives "Record changed. Reload before saving." |

## Rules and hidden logic

- **Signature**: meaning approved; content frozen with a SHA-256 digest.
- **Rechecked under lock**: still a draft, not drafted or changed by you, ready.

## Related pages

- Cleaning plan version
