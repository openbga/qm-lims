---
title: New specification
urls: catalog:specification_new
views: catalog.views.specification_new
templates: catalog/form.html
models: catalog.Specification, catalog.SpecificationRevision, catalog.Material
reviewed: 2026-12-14
summary: Create a specification for one material, stage and scope, with its draft version 1. You add its tests next, and another quality user approves it.
---

## Common tasks
### Create a specification
1. Enter the [[Code]] and [[Title]], then choose the [[Material]] and the [[Stage]].
2. Keep general in [[Scope]], or enter a market or customer overlay such as eu-market.
3. Enter the [[Basis]] for the limits, the [[Effective period]] and the [[Reason for change]].
4. Select [[Create draft]]. The new version opens, ready for its tests.
### Leave without creating
1. Select [[Cancel]] to return to the Specifications list.
## Good to know
- Only one specification can exist for each material, stage and scope. To change one, create a new version of it.
- The code, title, material, stage and scope cannot be changed after creation. The draft's basis and dates are fixed too.
- A lot assigned under several scopes gets each specification in full. A test stated differently holds the lot for a quality decision.
- You become the author of version 1, so another quality user must approve it.

## Purpose

Creates a specification (one material, one stage, one scope) together with its draft version 1. Tests are added afterwards on the version page.

## Who can use it

- Sign-in required. **quality** role only; others receive 403 Forbidden.
- The **admin** role alone does not grant this page: opening or submitting it returns 403 Forbidden. An administrator who also holds the quality role acts with that role only, with no exception to the independence rules.
- Independent approval comes later: another quality user must approve the version.

## Layout

- **Breadcrumbs**: Specifications and methods, New specification.
- **Intro**: "One specification covers one material at one stage for one scope. Version 1 starts as a draft; add tests, then ask another quality approver to sign it."
- **Form sections**: Specification, Basis, Effective period, Change control.
- **Buttons**: **Cancel** (back to the list) and **Create draft**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Create draft** | Always | Quality | Creates the specification and draft version 1, shows "Specification created as draft version 1. Add its tests." and opens the new version page |
| **Cancel** | Always | Quality | Returns to the Specifications list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Code | `Specification.code` | Slug (letters, numbers, hyphen, underscore), max 60, unique | Yes | Stable identifier. |
| Title | `Specification.title` | Text, max 200 | Yes | Descriptive title. |
| Material | `Specification.material` | Type-to-search choice of the materials (searches code and name) | Yes | Material the specification covers. |
| Stage | `Specification.stage` | Incoming material, In-process, Finished product, Stability | Yes | Stage of the material. |
| Scope | `Specification.scope` | Slug, max 60, default "general" | Yes | Help: "general, or a named market or customer overlay such as eu-market. A lot is assigned under every scope it falls under and each specification applies in full; where two state a test differently the lot is held for a quality decision." |
| Basis | `SpecificationRevision.basis` | Text | Yes | Help: "Scientific, compendial or contractual basis for these limits." |
| Effective from (time zone) | `SpecificationRevision.effective_from` | Date and time | Yes | Start of the effective period, inclusive. |
| Effective until (time zone) | `SpecificationRevision.effective_until` | Date and time | Yes | Exclusive end. Help text: "Exclusive end. Approving a later version that overlaps ends this one earlier." |
| Reason for change | `SpecificationRevision.change_reason` | Text, max 2000 | Yes | Why this change is made; stored on the new record and in its audit event. |


## Rules and hidden logic

- **Uniqueness**: one specification per material, stage and scope. "A specification already exists for this material, stage and scope. Create a new version of it instead."
- **Scope and lots**: a lot's requirements are assigned under one or more scopes, and the specification of each named scope applies to the lot in full. Specifications are never merged: a test that two of them state alike is one requirement, and a test they state differently holds the lot until quality signs which requirement applies. The scope name is compared exactly with the names entered for a lot.
- **Code**: "This specification code already exists." If another request saves the same code or applicability at the same moment (for example a double submission), the page shows "Another request saved a conflicting record at the same time. Reload and try again." and nothing is created.
- **Interval**: "The effective end must be after the start." (form) and "The effective end must be after the effective start." (server).
- **Reason**: "A reason is required." if blank at the server.
- **Draft start**: the version is created as Draft, version 1, record revision 1, author = you. Draft content (basis, dates) is fixed at creation; to change it, create a new version.
- **Audit**: events `specification.created` and `specification_revision.created`, both with your reason. No signature yet.
- Enter both times in the laboratory time zone shown beside **Effective from** and **Effective until**. The date and time pickers use the same zone, which defaults to UTC.
- **Form behaviour**: the page shows "Fields marked * are required. The change is recorded in the audit trail with your reason." An invalid or refused submission returns the form with status 422, keeps your entries and shows an error summary ("Check the highlighted field(s) below. Your entries were kept.") plus refusals from the server as form-level errors.

## Related pages

- [Specifications](/catalog/)
- Specification version (record page, opened after creation), where tests are added.
- [Materials](/catalog/materials/): a material must exist first.
