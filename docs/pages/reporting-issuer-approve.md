---
title: Approve laboratory details
urls: reporting:issuer_approve
views: reporting.issuer_views.approve
templates: reporting/issuer_form.html, reporting/_issuer.html
models: reporting.IssuingLaboratory, core.ElectronicSignature
reviewed: 2026-12-15
summary: Sign the version of the issuing laboratory’s contact details that new certificates and amendments will use.
---

## Common tasks
### Approve the details
1. Check the laboratory name, address and telephone number against your records.
2. Enter your signing username, reason and PIN.
3. Select [[Sign and approve]].
### Leave a draft unsigned
1. Select [[Cancel]].
2. Use [[New laboratory details]] to record a correction if necessary.

## Good to know
- You cannot approve your own draft.
- The approval takes effect immediately.
- Issued files retain their original details.

## Purpose

Give independent approval to a specific version of the issuing laboratory.

## Who can use it

A signed-in quality person other than the author may approve the latest draft. Other roles receive 403. The author returns to the history with an explanation.

## Layout

The signing card shows the person signing, version, revision, proposed contact details and signing fields.

## Actions

**Sign and approve** makes this version current and returns to the history. **Cancel** returns without signing.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Issuing laboratory | name, address, telephone | Text | — | Proposed certificate details |
| Version and revision | version, revision | Integers | — | Identifies the draft. The form also submits revision as a hidden field |
| Signing username | — | Text | Yes | Your current account |
| Signature PIN | — | Masked | Yes | Enter again for every attempt |
| Reason | AuditEvent.reason | Text | Yes | Why you approve |

## Rules and hidden logic

A replaced or approved version returns to the history. A stale revision requires another review. Failed PIN attempts count toward lockout. Approval advances the revision to 2 and records the signer, time, issuing_laboratory_approved signature and signed.issuing_laboratory_approved audit event together.

## Related pages

- [Issuing laboratory](/reports/issuer/)
- [New laboratory details](/reports/issuer/new/)
