---
title: Correct sampling record
urls: sampling:sampling_correct
views: sampling.views.sampling_correct
templates: catalog/form.html
models: sampling.SamplingRecord, sampling.SampleSource, quality.Sample
reviewed: 2026-12-14
summary: Correct a sampling record by adding a linked record with the right values. The original stays visible, marked Corrected, and the sample reference does not change.
---

## Common tasks
### Correct a sampling record
1. Change the values that were wrong. The form starts with the record's current values.
2. Enter a [[Reason for correction]] and select [[Record correction]].
### Leave without correcting
1. Select [[Cancel]] to return to the lot. Nothing is recorded.
## Good to know
- The original sampler stays on the record. You are recorded as the person who entered the correction.
- If the corrected record still has a deviation, quality must assess it again.
- Only the latest record of a lot in Quarantine can be corrected.
- Correcting makes you an author: you cannot assess this sample's deviation or sign the lot's QC disposition.
- The plan rules for containers, amount and deviation apply as when recording, against the plan version first used.

## Purpose

Corrects a sampling record by adding a linked, newer record. The original stays visible in the history.

## Who can use it

- Sign-in required. **analyst** role only; others receive 403 Forbidden. Any analyst may correct, not only the original sampler.
- The **admin** role alone does not grant this page: opening or submitting it returns 403 Forbidden. An administrator who also holds the analyst role acts with that role only, with no exception to the independence rules.
- Only the latest record of a quarantined lot: otherwise you are redirected to the lot with "Sampling for a dispositioned lot cannot be corrected here." (lot no longer in Quarantine) or "This record was already corrected. Correct the latest record." The server repeats both checks on submission.

## Layout

- **Breadcrumbs**: Sampling, lot number, "Correct <sample reference>". Title: "Correct sampling ·" and the sample reference.
- **Intro**: "A correction adds a linked record. The original stays visible in the history."
- **Record card**: Sample, Sampled by, Original containers.
- **Form** prefilled with the record's values: sections Sampling, Containers, Amount, "Deviation and reason". Buttons **Cancel** and **Record correction**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record correction** | Always | Analyst | Adds a linked correction, keeps the original samples and returns to the lot |
| **Cancel** | Always | Analyst | Returns to the lot |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Individual container samples, Separate lot sample, Composite samples | `SampleSource` | Existing rows | As recorded | Keep sample references and composite membership. Each positive quantity uses the plan’s unit with up to four decimal places. |
| Sampled at (time zone) | `SamplingRecord.sampled_at` | Date and time | Yes | Fixed for a grouped record. Other times cannot be in the future. |
| Location | `SamplingRecord.location` | Text, max 160 | Yes | Help: "Where the sample was taken." |
| Containers in lot | `SamplingRecord.containers_total` | Integer, at least 1 | Yes | Number of containers in the lot. |
| Containers sampled | `SamplingRecord.containers_sampled` | Integer, at least 1 | Yes | Number sampled. |
| Container identifiers | `SamplingRecord.container_ids` | Text | Yes | Help: "Identifiers of the containers sampled, e.g. C1, C4, C8." |
| Total amount collected | `SamplingRecord.quantity` | Decimal, 4 decimals, above 0 | Yes | Corrected amount. "Enter an amount greater than zero." otherwise. |
| Amount unit | `SamplingRecord.quantity_unit` | mg, g, kg, mL, L, units (items) | Yes | Must equal the plan's unit. |
| Deviation | `SamplingRecord.deviation` | Text | Conditional | Required when below the plan. |
| Reason for correction | `SamplingRecord.reason` | Text, max 2000 | Yes | Why the record is corrected; blank at start. |

## Rules and hidden logic

- The system checks that your account is active and still has the analyst role when saving.
- Check the sampling plan first. A correction cannot move the samples to a different plan. Keep the individual sample references, order, original collection time and composite membership. To add a missing container use **Record sampling** on the lot.
- For individual records the lot total cannot decrease. A receipt, a resample or the start of testing freezes the sources, amounts and initial storage. Ask quality to reconcile discrepancies. A resample keeps the original container ID.

- **Only the latest record of an open lot**: the two redirect messages above, also raised by the server.
- **Plan effective at sampling time**: "Sampling plan <plan> vN is not effective at this sampling time. Assign current requirements to the lot first." (on Sampled at) when the sampled time is outside the plan version's effective period.
- **Same checks as recording**: required containers and deviation rule against the plan version originally used, plus "More containers sampled than the lot contains." "Sampling time cannot be in the future." "The approved plan states amounts in <unit>."
- **What is kept**: the sample, assignment, plan version, purpose, original sample (for a resample) and original sampler stay the same; you are stored as the recorder. The sample reference cannot change.
- **Deviation assessment**: a correction that has a deviation creates a new pending assessment for the correction; the original's assessment no longer counts (the lot page still shows its old status on the corrected row, with no **Assess deviation** button).
- **Effect**: a new record linked to the original is added, the original shows "Corrected", the lot's record revision increases by 1, and audit event `sampling.corrected` stores the before and after.
- **Form behaviour**: the page shows "Fields marked * are required. The change is recorded in the audit trail with your reason." An invalid or refused submission returns the form with status 422, keeps your entries and shows an error summary ("Check the highlighted field(s) below. Your entries were kept.") plus refusals from the server as form-level errors.

## Related pages

- Lot requirements and sampling (record page).
