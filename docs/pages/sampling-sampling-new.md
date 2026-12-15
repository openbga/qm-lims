---
title: Record sampling
urls: sampling:sampling_new
views: sampling.views.sampling_new
templates: catalog/form.html
models: sampling.SamplingRecord, sampling.SampleSource, quality.Sample, sampling.LotAssignment
reviewed: 2026-12-14
summary: Record what was actually sampled from a lot against its approved sampling plan. Saving creates the lot’s samples, with you recorded as the sampler.
---

## Common tasks
### Record each sampled container
1. For a marked test, enter the total [[Containers in lot]] even on a later visit.
2. Enter one line per new container under [[Individual container samples]]. Separate the ID, sample reference, amount and storage at collection with vertical bars. Use the plan’s unit.
3. Enter a [[Separate lot sample]] if needed for unmarked tests. For [[Composite samples]], list individual references from this visit. Count each retained amount once.
4. Explain any shortfall in [[Deviation]], give a [[Reason]] and select [[Record sampling]]. Return to the lot to open the individual samples.
### Record a routine sample
1. Enter the [[Sample reference]], the sampling time and the [[Location]].
2. Enter [[Containers in lot]], [[Containers sampled]] and [[Container identifiers]].
3. Enter the [[Total amount collected]] in the plan's [[Amount unit]].
4. Enter a [[Reason]] and select [[Record sampling]].
### Record a resample for an investigation
1. In [[Purpose]], choose [[Resample for an investigation]].
2. Choose the [[Original sample]] it replaces, then complete the form as for a routine sample.
### Record sampling below the plan
1. If fewer containers or less material than the plan were sampled, describe it in [[Deviation]].
2. A quality person who did not sample or record it then assesses the deviation on the lot's page.
## Good to know
- A deviation is required when fewer containers or less than the plan's minimum amount are recorded.
- A deviation blocks QC disposition until quality accepts it.
- Enter a whole minute within the plan’s effective period. Future times cannot be used. A fresh demo plan includes the minute it was created.
- The amount unit must be the one the approved plan states.
- Recording sampling makes you an author of the lot's data, so you cannot sign its QC disposition.

## Purpose

Record what was sampled against the assigned plan and create each sample from this visit.

## Who can use it

- Sign-in required. **analyst** role only; others (including quality) receive 403 Forbidden.
- The **admin** role alone does not grant this page: opening or submitting it returns 403 Forbidden. An administrator who also holds the analyst role acts with that role only, with no exception to the independence rules.
- Opening the page checks whether sampling can be recorded. If not, you are redirected to the lot with the error "Only quarantined lots accept new samples.", "Assign approved requirements before recording sampling.", "Applicability hold: <hold reasons joined by '; '>" (requirements on hold) or "The assigned sampling plan is not approved." The page reads the lot's current requirements once and builds the form (plan facts, default amount unit) from that same reading, so a change made by someone else while the page opens cannot break it; the server re-reads and repeats the same checks under the lot lock when you submit, redirecting with the current reason if the requirements changed.
- You are recorded as the sampler.

## Layout

- **Breadcrumbs**: Sampling, lot number, Record sampling. Title: "Record sampling ·" and the lot number.
- **Intro**: "Record what was actually sampled. You are recorded as the sampler."
- **Record card**: Sampling plan (plan and basis), Minimum amount, Instructions. For marked tests, check **For each sampled container** and any **Validated procedure**. A reduced count shows the fixed number or percentage when that basis needs one.
- **Form sections**: Sample, Sampling, Containers, Amount, "Deviation and reason". Buttons **Cancel** and **Record sampling**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record sampling** | Always | Analyst | Creates the sampling record and each sample, then returns to the lot |
| **Cancel** | Always | Analyst | Returns to the lot |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Individual container samples | `SampleSource` | One row per container | Marked visits | Identifier and sample reference up to 80 characters each, positive amount with up to four decimal places and initial storage up to 160 characters. |
| Separate lot sample | `SampleSource` | One row | No | For mixed requirements only. Sample reference, amount and storage. |
| Composite samples | `SampleSource` | One row per composite | No | Sample reference, amount, storage and comma-separated individual sample references. |
| Expected assignment | `LotAssignment` | Hidden identifier | Marked visits | Refuses a changed assignment. |
| Sample reference | `Sample.reference` | Text, max 80, unique | Yes | Identifier of the new sample. |
| Purpose | `SamplingRecord.purpose` | Routine sampling, Separate lot sample for unmarked tests or Resample for an investigation; optional, defaults to routine | No | Help: "A resample is new material collected for an investigation." |
| Original sample | `SamplingRecord.resample_of` | Choice of this lot's samples that have a sampling record | Resamples only | Help: "Resamples only: the sampled original this resample replaces." Label "Original sample". |
| Sampled at (time zone) | `SamplingRecord.sampled_at` | Date and time, default now | Yes | When it was sampled; also the sample's collected time. Cannot be in the future. |
| Location | `SamplingRecord.location` | Text, max 160 | Yes | Help: "Where the sample was taken." |
| Containers in lot | `SamplingRecord.containers_total` | Integer, at least 1 | Yes | Number of containers in the lot. |
| Containers sampled | `SamplingRecord.containers_sampled` | Integer, at least 1 | Yes | Number of containers sampled. |
| Container identifiers | `SamplingRecord.container_ids` | Text | Yes | Help: "Identifiers of the containers sampled, e.g. C1, C4, C8." |
| Total amount collected | `SamplingRecord.quantity` | Decimal, up to 14 digits, 4 decimals, above 0 | Yes | Amount collected. "Enter an amount greater than zero." otherwise. |
| Amount unit | `SamplingRecord.quantity_unit` | mg, g, kg, mL, L, units (items); defaults to the plan's unit | Yes | Must equal the plan's unit. |
| Deviation | `SamplingRecord.deviation` | Text | Conditional | Help: "Required when fewer containers or less material than the plan were sampled." |
| Reason | `SamplingRecord.reason` | Text, max 2000 | Yes | Why this is recorded; stored in the audit event. |

## Rules and hidden logic

- A lot-size inspection needs a signed selection for the receipt before sampling. Once requirements are ready, the lot record offers **Record sampling** and an old **Add sample** link opens this form. A receipt correction holds sampling until quality reconciles the inspection. The required number of containers still comes from the sampling plan.

- The system checks that your account is active and still has the analyst role when saving.
- Never count an extra sample or a supplier result as a missing container. Use the rows shown for a marked visit. The separate amount and identifier fields apply to single samples.
- **Required containers** come from the approved plan and the number of containers in the lot: fixed number; 1 + square root of N rounded up; every container; or a percentage rounded up, never below 1 and never above the lot size.
- **Deviation**: when fewer containers than required or less than the plan's minimum amount are recorded, a deviation is required: "Record a deviation: plan requires <N> containers; <M> sampled; plan requires at least <amount> <unit>." (parts shown only for the shortfalls).
- **Other validations**: "More containers sampled than the lot contains." "Sampling time cannot be in the future." "Sampling plan <plan> vN is not effective at this sampling time. Assign current requirements to the lot first." (on Sampled at, when the time is outside the plan version's effective period) "The approved plan states amounts in <unit>." "This sample reference already exists." (if another request records the same reference at the same moment: "Another request saved a conflicting record at the same time. Reload and try again.") "The assigned sampling plan is not approved." "Only quarantined lots accept new samples." (these last two also appear as the redirect errors above)
- **Resample**: "Choose a sampled original sample of this lot to resample." when Resample has no original, or the original belongs to another lot or has no sampling record. "Only a resample names an original sample." when a routine sample names one. Whether a resample is authorised is not decided here.
- **Deviation assessment**: a record with a deviation creates a pending deviation assessment. Quality must accept it before the lot's sampling stops blocking QC disposition.
- **Hold**: if requirements are missing or on hold at submission, the hold reasons are shown as the error ("Applicability hold: ..." on the page redirect).
- **Effects, in one transaction**: a quality sample is created (lot revision +1, audit `sample.collected`) and a sampling record linking the lot, sample, assignment and plan version is stored (audit `sampling.recorded`).
- **Individual records** require the displayed assignment to remain current. Each ID appears once across current individual records for the lot, ignoring case. Record a new container on a further visit. One original sampling record and one sample per entered row commit together. The lot revision advances for each sample. The audit event includes the quantities, sources and storage.
- **Marked lines** use the largest recorded lot total. Without a validated procedure reference, every container is required. Otherwise the plan’s count applies. An accepted deviation cannot lower either count.
- A composite must use two or more distinct individual sample references from this record and stay within the approved maximum. It cannot replace an individual result. An ordinary sample can be entered after the visit with **Record a separate lot sample**. Only the other lines can use it.
- **Record a resample** for a marked lot requires one original individual and its exact container ID. A resample adds no new container.
- **Form behaviour**: the page shows "Fields marked * are required. The change is recorded in the audit trail with your reason." An invalid or refused submission returns the form with status 422, keeps your entries and shows an error summary ("Check the highlighted field(s) below. Your entries were kept.") plus refusals from the server as form-level errors.

## Related pages

- Lot requirements and sampling (record page).
- Quality lot record: the new sample appears there for testing.
