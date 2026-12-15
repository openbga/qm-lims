---
title: Maintenance or repair entry
urls: laboratory:equipment_work_detail
views: laboratory.work_views.equipment_work_detail
templates: ops/record.html
models: laboratory.Equipment, laboratory.EquipmentWork, laboratory.ServiceReport, core.AuditEvent, core.ElectronicSignature
reviewed: 2026-12-15
summary: See one maintenance or repair entry, who did the work, who recorded it, any report and the links to earlier or later corrections.
---

## Common tasks

### Check the work and supporting evidence

1. Read [[Work performed]], [[Work done]] and [[Performed by]].
2. Check [[Check or calibration required]]. Follow [[Equipment]] to see the instrument's current fitness.
3. If there is a [[Service report]], select its name to download the file.

### Follow a correction

1. Follow [[Corrected by]] to see the later entry and its [[Reason for correction]].
2. Follow [[Corrects]] to return to the earlier record.
3. If a further change is needed, open the most recent entry and select [[Correct work]].

## Good to know

- A corrected entry stays visible with its own report.
- The requirement shown here records what the work called for. The equipment record shows whether the instrument can be used now.
- Signatures and history here belong to the instrument. Recording or correcting work needs no second signature.

## Purpose

Review the work behind an entry in the equipment log, including earlier versions.

## Who can use it

Signed-in analysts, reviewers, Quality, administrators and auditors may view the entry and download the file. Other roles receive 403. Only analysts and Quality can correct work.

## Layout

The header identifies the instrument and entry and shows Recorded or Corrected. Details include the work and any linked file or corrections. The instrument's signatures and history follow.

## Actions

- **Equipment** opens the instrument record.
- The file name beside **Service report** downloads a verified binary attachment when a report exists. An integrity failure opens the equipment list with an error.
- **Corrects** and **Corrected by** open the preceding and following records when present.
- **Correct work** opens a correction form for an analyst or Quality on an entry without a later correction.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Equipment, entry | `Equipment.asset_id`, `EquipmentWork.kind`, `id` | Identifiers | — | Asset, work type and number |
| Work performed, Work done | `EquipmentWork.performed_at`, `description` | Local date and time, text | — | Work performed on this occasion |
| Performed by | `performed_by`, `provider` | Name | — | Staff member or outside service |
| Check or calibration required | `requires_check` | Yes or No | — | Requirement for use after the work |
| Recorded by, Recorded | `recorded_by`, `recorded_at` | Name, local date and time | — | Who entered the record and when |
| Service report, SHA-256 | `ServiceReport.filename`, `size`, `sha256` | File name, size and checksum | When attached | Identifies the file |
| Corrects, Corrected by, Reason for correction | `EquipmentWork.corrects`, `correction_reason` | Links and text | When present | Versions immediately before and after this entry and why this one was added |

## Rules and hidden logic

Viewing the entry makes no change and creates no signature or audit event. The latest record in each correction chain supplies the time and check requirement for future use. A pass at exactly the time of the work does not count.

## Related pages

- Equipment record
- Record maintenance or repair
- Correct work
