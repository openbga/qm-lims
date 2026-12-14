---
title: Add sample
urls: quality:sample_new
views: quality.views.sample_new
templates: quality/form.html
models: quality.Sample, quality.Lot, sampling.LotAssignment
reviewed: 2026-12-14
summary: Analysts record the reference and collection time of a sample from a quarantined lot. Lot-size inspections and individual container requirements use the sampling plan instead.
---

## Common tasks
### Add a sample
1. Enter a [[Reason]] for recording the sample.
2. Enter the sample [[Reference]] and the time in [[Collected at]]. It starts at the current time.
3. Select [[Add sample]]. You return to the lot record.
### Leave without saving
1. Select [[Cancel]] to return to the lot record. Nothing is saved.
## Good to know
- A sample reference must be unique across all lots, not only this one.
- Only a lot in Quarantine accepts new samples.
- Use [[Record sampling]] to create a sample with the plan evidence required for release. You cannot reuse a reference from [[Add sample]] to attach that evidence later.
- If requirements are on hold, check [[Requirements and sampling]]. A lot-size inspection needs a signed selection and a current receipt before you can record sampling.
- Adding a sample changes the lot's record revision, so a signing page opened earlier fails and must be reloaded.

## Purpose

Record a sample taken from a quarantined lot so results can be recorded against it.

## Who can use it

- Signed-in analysts only. Others receive 403. The lot record offers **Add sample** in quarantine when no requirements are assigned or when the ready assignment requires neither a lot-size inspection nor individual container samples.

## Layout

- Breadcrumbs Lots › the lot number, the title "Add sample · <lot number>", the required-fields note, the form, **Cancel** and **Add sample**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Add sample** | Always | Analyst | Creates the sample and returns to the lot record |
| **Cancel** | Always | Any | Returns to the lot record without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | Audit event reason | Text, max 2000 | Yes | Why the sample is recorded |
| Reference | `Sample.reference` | Text, max 80 | Yes | Sample identifier; unique across all lots |
| Collected at | `Sample.collected_at` | Date and time, deployment time zone | Yes | When the sample was taken; defaults to now |

## Rules and hidden logic

- The system checks that your account is active and still has the analyst role when saving.
- This form records only the sample reference and time. Native disposition requires a sampling record for each sample against the assigned plan and an accepted independent assessment of any deviation. **Record sampling** creates its own sample.
- When requirements are on hold, including while an inspection awaits selection, an old link or submission returns to the lot’s requirements with the reason. A signed lot-size inspection or individual container requirement opens **Record sampling** instead. If the receipt has changed, the lot’s requirements explain the hold.
- Saving checks the current assignment again under the lot lock. A hold or inspection introduced since the page opened prevents the identity-only entry. No sample, revision or audit event is added.
- **Lot state**: only a Quarantine lot accepts samples ("Only quarantined lots accept new samples."). The lot is locked while saving.
- **Uniqueness**: "This sample reference already exists."
- **Revision**: the lot revision increases by 1, so open signing pages for this lot must be reloaded.
- **Audit**: writes `sample.collected` with lot, reference and collection time.
- Unknown lot: 404. Errors return status 422 with entered values kept.

## Related pages

- Lot record.
- Lot requirements and sampling; Record sampling.
- Record result (development-only manual result).
