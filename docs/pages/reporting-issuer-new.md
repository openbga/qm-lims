---
title: New laboratory details
urls: reporting:issuer_new
views: reporting.issuer_views.new
templates: reporting/issuer_form.html
models: reporting.IssuingLaboratory
reviewed: 2026-12-15
summary: Record the laboratory name, address and telephone number for a second quality person to check.
---

## Common tasks
### Create the first draft
1. Enter the contact details as recipients should see them.
2. Give a reason and select [[Record laboratory details]].
### Correct a draft
1. Review all three details, including any copied from the previous draft.
2. Record a new version and ask another quality person to approve it.

## Good to know
- All three contact fields print on certificates.
- The last approved version stays in force until another one is signed.
- A new draft replaces any unsigned draft.

## Purpose

Prepare one site’s certificate contact details for independent approval.

## Who can use it

Only signed-in quality staff. Others receive 403.

## Layout

The contact fields and reason appear above the actions. The latest version supplies the starting details, if any.

## Actions

**Record laboratory details** returns to the version history after saving. **Cancel** returns without saving.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Laboratory name | name | Text | Yes | Up to 160 characters |
| Address | address | Text | Yes | Up to 400 characters |
| Telephone number | telephone | Text | Yes | Include any international prefix, up to 60 characters |
| Reason | AuditEvent.reason | Text | Yes | Why the version is needed, up to 2000 characters |
| expected_version | version | Hidden integer | Yes | Latest version when opened, zero for the first draft |

## Rules and hidden logic

A successful save creates the next version at revision 1 and records issuer.drafted with your name and reason. Blank fields or a newer draft return 422. If the details changed, open the latest version again.

## Related pages

- [Issuing laboratory](/reports/issuer/)
- [Certificates of analysis](/reports/)
