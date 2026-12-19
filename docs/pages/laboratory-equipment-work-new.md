---
title: Record maintenance or repair
urls: laboratory:equipment_work_new, laboratory:service_report_download
views: laboratory.work_views.equipment_work_new, laboratory.work_views.service_report_download
templates: ops/upload.html, 413.html
models: laboratory.Equipment, laboratory.EquipmentWork, laboratory.ServiceReport, core.AuditEvent
reviewed: 2026-12-19
summary: Record who worked on the instrument and what they did. Attach the service report and decide whether the instrument needs a check or calibration before use.
---

## Common tasks

### Record work by a staff member

1. Choose [[Maintenance]] or [[Repair]] under [[Entry type]]. In [[Work performed]], enter the date and time to the second.
2. Describe the [[Work done]] and select the [[Staff member]] who did it.
3. If the work affects fitness for use, select [[Require a check or calibration before use]].
4. Select [[Record work]].

### Attach a report from an outside service

1. Enter the type, date, time and work done. Name the [[Outside service]] and leave [[Staff member]] empty.
2. Choose the file in [[Service report]] and check whether a later check or calibration is required.
3. Select [[Record work]]. In the [[Equipment log]], open the file name to download it.

## Good to know

- To block use after work, the check or calibration must be required on the entry. To take equipment out of service, use the separate action on the equipment record.
- A passing check or accepted passing calibration counts only if performed after the work. Approving an earlier calibration later does not count.
- A time ending in 00 seconds covers the whole minute. A measurement in that minute, or in the same second for other times, counts only if taken after you save the entry.
- The file stays with the entry. A correction can attach a replacement and keeps the earlier file.
- Downloaded service reports come from their uploader. Treat the files as untrusted.

## Purpose

Add one maintenance or repair entry to the instrument's history. The service report download on the equipment record and work entry is covered here too.

## Who can use it

Signed-in analysts and Quality can record work. Analysts, reviewers, Quality, administrators and auditors may download reports. Other roles receive 403 before the lookup.

## Layout

The dialog or page shows the equipment ID and size limit above the form. The download has no page. An oversized request may instead show **Upload too large**.

## Actions

- **Record work** saves the entry and returns to the equipment record with “Work recorded.”
- **Cancel** returns to equipment without saving.
- Selecting a report name downloads the original bytes after the server verifies their size and checksum. If either differs, the server refuses the file and opens the equipment list with an error.
- **Return to the form** on the size error page starts again.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Equipment, Size limit | `Equipment.asset_id`, deployment limit | Text, file size | — | Check the instrument and allowed size |
| Entry type | `EquipmentWork.kind` | Choice | Yes | Maintenance by default, or Repair |
| Work performed | `EquipmentWork.performed_at` | Local date and time | Yes | When the work took place |
| Work done | `EquipmentWork.description` | Up to 2,000 characters | Yes | Description of the work |
| Staff member | `EquipmentWork.performed_by` | Search active users | One performer | Who did the work |
| Outside service | `EquipmentWork.provider` | Up to 160 characters | One performer | External provider |
| Require a check or calibration before use | `EquipmentWork.requires_check` | Checkbox | No | Starts clear. Selecting it blocks use until a later pass |
| Service report | `EquipmentWork.report`, `ServiceReport.content` | One file | No | The original file, including its base name, size, declared type and SHA-256 |
| Expected revision (hidden) | `Equipment.revision` | Integer | Yes | Equipment version shown |

## Rules and hidden logic

After lab registration, the staff list offers active people assigned to the current lab.

Select exactly one performer. Work in the future, an invalid date or a changed equipment revision is refused. A rejected form returns status 422. File names must have a usable base name of at most 200 characters. Empty files and uploads above the per-file or shared storage limit are refused. A request over the request limit returns 413. Downloads are private, uncached binary attachments. A download adds no audit event.

Saving creates an immutable entry, raises the equipment revision and records `equipment.work_recorded` with your identity, the work and any file details in one transaction. No second signature is required. A required pass uses the actual measurement time. Other checks, qualification, calibration and service restrictions continue to apply.

## Related pages

- Equipment record
- Maintenance or repair entry
- Correct work
- Record instrument check
- Record calibration
