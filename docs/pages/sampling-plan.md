---
title: Sampling plan record
urls: sampling:plan
views: sampling.views.plan_detail
templates: sampling/plan_detail.html
models: sampling.SamplingPlan, sampling.SamplingPlanRevision, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-14
summary: One sampling plan with every version, newest first: what to sample, the effective period, signatures and history. Quality users add versions and approve or withdraw drafts here.
---

## Common tasks
### Create a new version
1. Select [[New version]]. Only quality users see it.
### Approve a draft version
1. On the draft's card, select [[Review and approve]]. It shows only to a quality user who did not author or edit that draft.
2. Sign with your PIN on that page.
### Withdraw a draft
1. On the draft's card, select [[Withdraw draft]] and give a reason on that page.
## Good to know
- You cannot approve a draft you authored or edited. The card then says another quality approver must sign.
- Approved versions are never edited. To change a plan, create a new version.
- Approving a later version that overlaps an approved one retires the earlier one. It keeps its approved content and signature.
- Lots keep the plan version frozen when their requirements were assigned.

## Purpose

Shows a sampling plan with every version, its content, signatures and history. Quality users manage drafts here.

## Who can use it

- Sign-in required. Viewing requires one of **analyst**, **reviewer**, **quality**, **admin** or **auditor**; others receive 403 Forbidden.
- **admin** without a laboratory role can view everything here but sees no create, edit, approval or signing controls. An administrator who also holds the lab role an action needs gets that action, under the same independence rules.
- **New version**, **Withdraw draft**: **quality** role only (**Withdraw draft** on drafts).
- **Review and approve**: quality, draft, and only when you did not author or edit that version; otherwise "Another quality approver must sign this draft." is shown, or, when a later version is already approved for the same dates, that reason.

## Layout

- **Breadcrumbs**: Sampling, Sampling plans, plan code. Under the heading: title, material code and stage.
- **One card per version**, newest first: heading "Version N" with status; draft buttons for quality; facts Material and stage, Containers to sample, Minimum total amount, Instructions, Rationale, Effective, Record revision, Author; then signatures or "Not signed."
- **Empty state**: "No versions" ("Create the first version of this plan.").
- **History**: audit events for the plan and all its versions, oldest first.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New version** | Quality role | Quality | Opens the New version form |
| **Withdraw draft** | Draft, quality | Quality | Opens the Withdraw page |
| **Review and approve** | Draft, quality, independent of author and editors, and no later version is already approved for the same dates (otherwise the card says why in its place) | Quality | Opens the Approve page |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Containers to sample | `SamplingPlanRevision.basis`, `parameter` | Basis with count or percentage if applicable | — | Ordinary sampling rule. |
| For each sampled container | `SamplingPlanRevision.basis`, `parameter`, `validated_procedure` | Basis | — | Every container unless the version names the procedure that supports a lower count. |
| Validated procedure | `SamplingPlanRevision.validated_procedure` | Text | — | The site reference when supplied. |
| Composites | `SamplingPlanRevision.composite_allowed`, `max_composite` | Permission and limit | — | When a previous version has no approved maximum, a composite cannot be recorded. |
| Minimum total amount | `SamplingPlanRevision.minimum_quantity`, `quantity_unit` | Decimal with unit | — | Least amount to collect. |
| Instructions | `SamplingPlanRevision.instructions` | Text | — | Procedure. |
| Rationale | `SamplingPlanRevision.rationale` | Text | — | Why the plan is representative. |
| Effective | `SamplingPlanRevision.effective_from`, `effective_until`, `superseded_from`, `superseded_by` | Date and time range | — | End exclusive. When a later version retired it, a second line reads "Superseded by version N from <time>", or "Superseded by version N before it took effect" when it never applied. |
| Record revision | `SamplingPlanRevision.revision` | Integer | — | Increases at approval and withdrawal. |
| Author | `SamplingPlanRevision.author` | User | — | Who created the version. |

## Rules and hidden logic

- **Immutability**: approved and withdrawn versions cannot be changed at the database level; draft content is fixed at creation.
- **Effective intervals** are half-open. The version used for new lots is the approved one that applies now: inside its period and not superseded. Approving a later version whose period overlaps an approved one retires the earlier one from the later of the new version's start and the moment of approval (never retroactively); the earlier version keeps its approved content and signature. Approving a draft that overlaps an approved version numbered after it is refused. Lots keep the versions frozen for them.
- **Independence**: the author, or anyone who changed the draft, cannot approve it.
- **Order**: versions newest first; history oldest first.
- Audit actions are shown as stored, for example `sampling_plan_revision.created`.

## Related pages

- [Sampling plans](/sampling/plans/)
- New version, Approve sampling plan, Withdraw draft.
- Lot requirements and sampling pages link to the plan frozen for a lot.
