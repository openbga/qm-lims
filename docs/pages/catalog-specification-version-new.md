---
title: New version of a specification
urls: catalog:specification_version_new
views: catalog.views.specification_version_new
templates: catalog/form.html
models: catalog.SpecificationRevision, catalog.SpecificationTest
reviewed: 2026-12-15
summary: Create the next draft version of a specification. It starts with the tests of the latest version; you give a new basis, effective period and reason.
---

## Common tasks
### Create a new version
1. Enter the [[Basis]] for the limits and the [[Effective period]]. Nothing is prefilled.
2. Give the [[Reason for change]] and select [[Create draft version]]. The new version opens.
3. Remove or add tests there, then ask another quality user to approve it.
### Leave without creating
1. Select [[Cancel]] to return to the specification.
## Good to know
- A new draft copies the sample-unit plans. To change the number of units or a limit, remove and replace the test in the draft and get independent approval.
- Tests are copied from the highest-numbered version whatever its status, even a withdrawn one.
- Copied tests cannot be edited. To change one, remove it and add it again.
- When approved, this version retires an earlier approved version it overlaps, from its start or from the moment of approval if that is later.
- You become the author, so another quality user must approve this version.

## Purpose

Creates the next draft version of an existing specification, starting from the tests of its latest version.

## Who can use it

- Sign-in required. **quality** role only; others receive 403 Forbidden.
- The **admin** role alone does not grant this page: opening or submitting it returns 403 Forbidden. An administrator who also holds the quality role acts with that role only, with no exception to the independence rules.

## Layout

- **Breadcrumbs**: Specifications and methods, the specification code, New version. Title: "New version of" and the code.
- **Intro**: "The new draft copies the tests of the latest version. When it is approved, an earlier approved version whose effective period it overlaps stops applying from this version's start, or from the moment of approval if that is later."
- **Form sections**: Basis, Effective period, Change control.
- **Buttons**: **Cancel** (back to the specification) and **Create draft version**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Create draft version** | Always | Quality | Creates draft version N+1, shows "Draft <code> vN created from the latest version." and opens the version page |
| **Cancel** | Always | Quality | Returns to the specification |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Basis | `SpecificationRevision.basis` | Text | Yes | Help: "Scientific, compendial or contractual basis for these limits." Not prefilled from the previous version. |
| Effective from (time zone) | `SpecificationRevision.effective_from` | Date and time | Yes | Start of the effective period, inclusive. |
| Effective until (time zone) | `SpecificationRevision.effective_until` | Date and time | Yes | Exclusive end. Help text: "Exclusive end. Approving a later version that overlaps ends this one earlier." |
| Reason for change | `SpecificationRevision.change_reason` | Text, max 2000 | Yes | Why this change is made; stored on the new record and in its audit event. |


## Rules and hidden logic

- **Numbering**: the new version number is the highest existing number plus one.
- **Copied tests**: every test line of the highest-numbered version, whatever its status (including Withdrawn), is copied into the new draft with you as creator. You can then add or remove lines. Lines cannot be edited: a copied qualitative line without an expected outcome (from a version approved before outcomes were recorded), or any copied line that no longer meets the Add test rules, must be removed and added again before the draft can be approved.
- **Interval**: "The effective end must be after the start." Overlap is worked out only at approval, where this version retires an earlier approved version whose period it overlaps (see Approve specification version), not here.
- **Several drafts** may exist at once; the page does not prevent it.
- **Audit**: `specification_revision.created`, recording which version the tests were copied from, with your reason.
- Enter both times in the laboratory time zone shown beside **Effective from** and **Effective until**. The date and time pickers use the same zone, which defaults to UTC.
- **Form behaviour**: the page shows "Fields marked * are required. The change is recorded in the audit trail with your reason." An invalid or refused submission returns the form with status 422, keeps your entries and shows an error summary ("Check the highlighted field(s) below. Your entries were kept.") plus refusals from the server as form-level errors.

## Related pages

- Specification (record page).
- Specification version (record page), opened after creation.
