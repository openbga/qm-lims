---
title: Record preparation
urls: sampling:sample_prepare, sampling:aliquot_prepare
views: sampling.preparation_views.record_preparation
templates: catalog/form.html
models: sampling.SamplePreparation, sampling.SampleReceipt, sampling.SampleAliquot, quality.Lot, quality.Sample, core.AuditEvent
reviewed: 2026-12-14
summary: Record work you performed on a received lot sample or one of its aliquots. The record identifies you, the material, when you prepared it and which version of the procedure you used.
---

## Common tasks
### Record your preparation
1. Check [[Lot]], [[Sample]] and, when shown, [[Aliquot]]. Check that [[Prepared by]] names you.
2. Set [[Prepared at]] to the time you did the work. Enter [[Procedure reference]] and [[Procedure version]] from the document you used.
3. Describe the [[Work performed]], give a [[Reason]] and select [[Record preparation]].
### Switch to the right source
1. Select [[Cancel]] if the material shown is wrong.
2. Open the right sample or aliquot. Select [[More]] and then [[Record preparation]] there.

## Good to know
- Only an analyst can record a preparation. Record your own work while the lot is in quarantine.
- A sample needs an accepted receipt even when testing can start without one. The source must have material left.
- This record leaves the quantity unchanged. Record any quantity a test used on that test.
- You cannot decide this lot once you record a preparation, even if you also hold the quality role.

## Purpose

Keep a dated account of the work on one sample or aliquot with the procedure reference used for that work.

## Who can use it

Sign in as an analyst. Other roles alone receive 403, including admin. A missing source returns 404. An unavailable source sends you back to its record with the reason.

## Layout

Breadcrumbs lead back to the sample and, for an aliquot, its record. The introduction, source and preparer appear above the form. With JavaScript the form opens in a medium dialog.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record preparation** | Form open | Analyst | Saves and opens the new record with a confirmation. Invalid entries stay on the form with errors (422) |
| **Cancel** | Form open | Analyst | Returns to the source without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Lot, Sample, Aliquot | `Sample.lot`, `SamplePreparation.sample`, `.aliquot` | Identifiers | — | The source you opened. Aliquot appears only when you started from one |
| Prepared by | `SamplePreparation.prepared_by` | User | — | The signed-in analyst also records this entry |
| Prepared at | `SamplePreparation.prepared_at` | Local date and time, initially now | Yes | When the work took place |
| Procedure reference | `SamplePreparation.procedure` | Text, max 160 | Yes | Identifier of the procedure used |
| Procedure version | `SamplePreparation.procedure_version` | Text, max 60 | Yes | The version used for this work |
| Work performed | `SamplePreparation.work` | Text, max 2000 | Yes | What you did to this material |
| Reason | `SamplePreparation.reason`, `AuditEvent.reason` | Text, max 2000 | Yes | Why you recorded the work |
| expected_revision (hidden) | `Lot.revision` | Integer | Yes | Lot revision seen when the form opened |

## Rules and hidden logic

- The lot must be in quarantine. The sample must have an accepted receipt and still be on hand. An aliquot must belong to that sample and still be stored. The selected source must have a quantity left after aliquots and tests.
- The time cannot be in the future or before the minute of receipt, quality acceptance or taking the aliquot, whichever applies last. The procedure and version are references you supply. The form does not verify document approval.
- Saving checks access, revision and availability again under lock. If the lot changed, reload and check the new record before submitting again.
- The entry, one increase in the lot revision and the `sample.preparation_recorded` audit event save together. No signature or PIN is requested. The recorder counts as a lot author.

## Related pages

- [Samples](/sampling/samples/)
- Sample record, Aliquot record
- Sample preparation
