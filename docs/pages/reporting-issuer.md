---
title: Issuing laboratory
urls: reporting:issuer
views: reporting.issuer_views.details
templates: reporting/issuer.html
models: reporting.IssuingLaboratory, core.ElectronicSignature
reviewed: 2026-12-15
summary: Check which laboratory details will appear on new certificates. Quality staff can record a new version or approve another person’s draft.
---

## Common tasks
### Check the current address
1. Read [[In force]] for the approved version.
2. Compare the name, address and telephone number with the version history.
### Replace an address
1. Select [[New laboratory details]].
2. Record the new address and the reason.
3. Ask another quality person to select [[Approve laboratory details]] and sign.

## Good to know
- Without an approved version, quality cannot issue or amend a certificate.
- A draft leaves the previous approval in force.
- New details never change a certificate already issued.

## Purpose

Identify the laboratory responsible for certificates and see earlier versions.

## Who can use it

Signed-in analysts, reviewers, auditors, administrators and quality staff can read this page. Only quality staff see the actions. Other roles receive 403.

## Layout

A notice explains a missing approval or a pending version. **In force** shows the latest approved contact details. **Laboratory details** lists the history or says “No laboratory details recorded yet.”

## Actions

- **New laboratory details** opens a draft form.
- **Approve laboratory details** opens the signature form for the latest draft. Its author cannot do this.
- Use the page controls to read older versions.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Version | version | Integer | — | Newest first |
| Laboratory | name, address, telephone | Text | — | Contact details printed together |
| Recorded by | author, created_at | Person and time | — | Draft author and time |
| Approval | ElectronicSignature | Signature or status | — | Signer, time and revision, or awaiting approval or replaced before approval |

## Rules and hidden logic

The history uses server paging. Only the newest unsigned draft can be signed. Opening this page writes no audit event.

## Related pages

- [Certificates of analysis](/reports/)
- [New laboratory details](/reports/issuer/new/)
- Approve laboratory details for a particular version.
