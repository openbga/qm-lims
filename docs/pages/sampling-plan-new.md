---
title: New sampling plan
urls: sampling:plan_new
views: sampling.views.plan_new
templates: catalog/form.html
models: sampling.SamplingPlan, sampling.SamplingPlanRevision, catalog.Material
reviewed: 2026-12-14
summary: Create a sampling plan for one material at one stage, with its draft version 1. Another quality user approves the version before lots can be sampled against it.
---

## Common tasks
### Create a sampling plan
1. Enter the [[Code]] and [[Title]], and choose the [[Material]] and [[Stage]].
2. Choose the [[Basis]] and, for a fixed or percentage plan, the [[Parameter]].
3. Enter the [[Minimum total amount]], [[Amount unit]], [[Instructions]], [[Rationale]] and effective period.
4. Enter a [[Reason for change]] and select [[Create draft]].
### Have version 1 approved
1. Another quality user selects [[Review and approve]] on the plan's page and signs.
## Good to know
- Marked tests require every container unless the plan names a [[Validated procedure reference]]. A composite cannot provide individual results.
- A second plan for the same material and stage is refused. Create a new version of the existing plan instead.
- The draft's content is fixed once created. To change it, create a new version.
- The effective end is exclusive. Approving a later version that overlaps ends this one earlier.

## Purpose

Creates a sampling plan for one material at one stage together with its draft version 1.

## Who can use it

- Sign-in required. **quality** role only; others receive 403 Forbidden.
- The **admin** role alone does not grant this page: opening or submitting it returns 403 Forbidden. An administrator who also holds the quality role acts with that role only, with no exception to the independence rules.

## Layout

- **Breadcrumbs**: Sampling, Sampling plans, New sampling plan.
- **Intro**: "One plan covers one material at one stage. Another quality approver signs each version before lots can be sampled against it."
- **Form sections**: Plan, Containers to sample, Composites, Amount, Procedure, Effective period, Change control.
- **Buttons**: **Cancel** (to Sampling plans) and **Create draft**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Create draft** | Always | Quality | Creates the plan and draft version 1, shows "Sampling plan created with draft version 1." and opens the plan |
| **Cancel** | Always | Quality | Returns to the list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Code | `SamplingPlan.code` | Slug, max 60, unique | Yes | Stable identifier. |
| Title | `SamplingPlan.title` | Text, max 200 | Yes | Plan title. |
| Material | `SamplingPlan.material` | Choice of all materials | Yes | Material covered. |
| Stage | `SamplingPlan.stage` | Incoming material, In-process, Finished product, Stability | Yes | Stage covered. |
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

- **Code**: "This plan code already exists." If another request saves the same code or material and stage at the same moment (for example a double submission), the page shows "Another request saved a conflicting record at the same time. Reload and try again." and nothing is created.
- **Uniqueness**: "A sampling plan already exists for this material and stage. Create a new version of it instead."
- **Parameter shape**: "Enter a positive count or percentage." "A fixed plan needs a whole number of containers." "A percentage cannot exceed 100." "This basis takes no parameter." (for 1 + √N and Every container).
- **Amount**: "Enter an amount greater than zero."
- **Interval**: "The effective end must be after the start." (form) and "The effective end must be after the effective start." (server).
- **Draft start**: version 1 is a draft, record revision 1, author = you. Its content is fixed at creation; change it with a new version.
- **Audit**: `sampling_plan.created` and `sampling_plan_revision.created` with your reason. No signature yet.
- Enter both times in the laboratory time zone shown beside **Effective from** and **Effective until**. The date and time pickers use the same zone, which defaults to UTC.
- **Form behaviour**: the page shows "Fields marked * are required. The change is recorded in the audit trail with your reason." An invalid or refused submission returns the form with status 422, keeps your entries and shows an error summary ("Check the highlighted field(s) below. Your entries were kept.") plus refusals from the server as form-level errors.

## Related pages

- [Sampling plans](/sampling/plans/)
- Sampling plan (record page), opened after creation.
- [Materials](/catalog/materials/)
