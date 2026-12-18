---
title: New version of a sampling plan
urls: sampling:plan_version_new
views: sampling.views.plan_version_new
templates: catalog/form.html
models: sampling.SamplingPlanRevision
reviewed: 2026-12-14
summary: Create the next draft version of a sampling plan. Another quality user approves it before lots can be sampled against it.
---

## Common tasks
### Create a draft version
1. Choose the [[Basis]] and, for a fixed or percentage plan, the [[Parameter]].
2. Enter the [[Minimum total amount]], [[Amount unit]], [[Instructions]] and [[Rationale]].
3. Set the effective period, enter a [[Reason for change]] and select [[Create draft version]].
### Have the version approved
1. Another quality user selects [[Review and approve]] on the plan's page and signs.
## Good to know
- Marked tests require every container unless the plan names a [[Validated procedure reference]]. A composite cannot provide individual results.
- The form starts with [[Fixed number of containers]]. It does not copy the previous version.
- Approving this version retires an earlier approved version whose period it overlaps, never retroactively.
- Lots keep the plan version frozen when their requirements were assigned.
- You cannot approve a version you created.

## Purpose

Creates the next draft version of a sampling plan.

## Who can use it

- Sign-in required. **quality** role only; others receive 403 Forbidden.
- The **admin** role alone does not grant this page: opening or submitting it returns 403 Forbidden. An administrator who also holds the quality role acts with that role only, with no exception to the independence rules.

## Layout

- **Breadcrumbs**: Sampling, Sampling plans, plan code, New version. Title: "New version of" and the code.
- **Form sections**: Containers to sample, Composites, Amount, Procedure, Effective period, Change control.
- **Buttons**: **Cancel** (back to the plan) and **Create draft version**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Create draft version** | Always | Quality | Creates draft version N+1, shows "Draft <code> vN created." and returns to the plan |
| **Cancel** | Always | Quality | Returns to the plan |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Basis | `SamplingPlanRevision.basis` | Fixed number of containers; 1 + √N containers, rounded up; Every container; Percentage of containers, rounded up | Yes | How many containers to sample. Defaults to Fixed number of containers. |
| Parameter | `SamplingPlanRevision.parameter` | Decimal, up to 8 digits, 3 decimals | Fixed and percentage only | An asterisk appears for those two bases. Enter a positive whole number for a fixed plan, or a percentage above 0 and up to 100. Leave blank for the other bases. |
| Compositing allowed | `SamplingPlanRevision.composite_allowed` | Checkbox | No | Allow a blend of individual container samples from one record. |
| Maximum containers per composite | `SamplingPlanRevision.max_composite` | Integer from 2 | When compositing is allowed | Most containers permitted in a blend. Leave blank when composites are prohibited. |
| Validated procedure reference | `SamplingPlanRevision.validated_procedure` | Text, max 200 | No | Identifies the separately validated procedure supporting a reduced count on marked lines. |
| Minimum total amount | `SamplingPlanRevision.minimum_quantity` | Decimal, up to 14 digits, 4 decimals, above 0 | Yes | Minimum total amount to collect. |
| Amount unit | `SamplingPlanRevision.quantity_unit` | mg, g, kg, mL, L, units (items) | Yes | Unit of the amounts. |
| Instructions | `SamplingPlanRevision.instructions` | Text | Yes | Sampling tools, location, precautions, labelling. |
| Rationale | `SamplingPlanRevision.rationale` | Text | Yes | Help: "Why the plan is representative. A sampling scheme is a configured choice reviewed by quality, not a legal requirement." |
| Effective from (time zone) | `SamplingPlanRevision.effective_from` | Date and time | Yes | Start of the effective period, inclusive. |
| Effective until (time zone) | `SamplingPlanRevision.effective_until` | Date and time | Yes | Exclusive end. Help text: "Exclusive end. Approving a later version that overlaps ends this one earlier." |
| Reason for change | `SamplingPlanRevision.change_reason` | Text, max 2000 | Yes | Why this change is made; stored on the new record and in its audit event. |


## Rules and hidden logic

- **Numbering**: highest existing version number plus one. The form is not prefilled from earlier versions.
- **Parameter shape**: "Enter a positive count or percentage." "A fixed plan needs a whole number of containers." "A percentage cannot exceed 100." "This basis takes no parameter." (for 1 + √N and Every container).
- **Amount**: "Enter an amount greater than zero."
- **Interval**: "The effective end must be after the start." (form) and "The effective end must be after the effective start." (server).
- **Overlap** with approved versions is worked out only at approval: approving this version retires an earlier approved version whose period it overlaps (see Approve sampling plan version).
- **Audit**: `sampling_plan_revision.created` with your reason.
- Enter both times in the laboratory time zone shown beside **Effective from** and **Effective until**. The date and time pickers use the same zone, which defaults to UTC.
- **Form behaviour**: the page shows "Fields marked * are required. The change is recorded in the audit trail with your reason." An invalid or refused submission returns the form with status 422, keeps your entries and shows an error summary ("Check the highlighted field(s) below. Your entries were kept.") plus refusals from the server as form-level errors.

## Related pages

- Sampling plan (record page).
