---
title: Correct work
urls: laboratory:equipment_work_correct
views: laboratory.work_views.equipment_work_correct
templates: ops/upload.html, 413.html
models: laboratory.Equipment, laboratory.EquipmentWork, laboratory.ServiceReport, core.AuditEvent
reviewed: 2026-12-19
summary: Correct a maintenance or repair entry with a reason. Both entries remain in the log with links between them.
---

## Common tasks

### Correct the date or performer

1. Open the entry in the [[Equipment log]] and select [[Correct work]].
2. Check [[Work performed]], [[Staff member]] and [[Outside service]]. Change the mistaken value.
3. Explain the change in [[Reason for correction]] and select [[Save correction]].

### Replace a service report

1. Check the existing file name beside [[Service report]] above the form.
2. Choose the replacement in [[Service report]] and enter a [[Reason for correction]].
3. Select [[Save correction]]. The earlier entry still opens the original file.

## Good to know

- A correction can add a required check or calibration. It cannot remove one.
- Keep the original staff member even if their account is now inactive. A replacement must have an active account.
- Leaving the file field empty keeps the current report.
- Enter the time to the second. A time ending in 00 seconds covers the whole minute. A reading in that interval must follow the save. Check fitness again after a correction.
- If another person already corrected the entry, open the newer entry before making another correction.

## Purpose

Preserve each version of work done on an instrument and the reason for changing it.

## Who can use it

Signed-in analysts and Quality can open and submit this form. Other users receive 403.

## Layout

The dialog or page identifies the equipment, file size limit, earlier entry and any report. The form starts with the earlier values and an empty correction reason and file selector.

## Actions

- **Save correction** adds a new linked entry and opens the equipment record with “Work corrected.”
- **Cancel** returns to the earlier entry without saving.
- **Return to the form** after an oversized request starts again.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Equipment, Corrects | `Equipment.asset_id`, `EquipmentWork.corrects` | Identifiers | — | Instrument and prior work entry |
| Size limit, Service report | `ServiceReport.filename` | Size and file name | — | Maximum file size and current report, if any |
| Entry type | `EquipmentWork.kind` | Choice | Yes | Maintenance or Repair |
| Work performed | `EquipmentWork.performed_at` | Local date and time | Yes | Corrected time of the work |
| Work done | `EquipmentWork.description` | Up to 2,000 characters | Yes | Work performed |
| Staff member | `EquipmentWork.performed_by` | Search active users | One performer | Staff member who did the work |
| Outside service | `EquipmentWork.provider` | Up to 160 characters | One performer | External provider |
| Require a check or calibration before use | `EquipmentWork.requires_check` | Checkbox | No | Locked on when already required |
| Service report | `EquipmentWork.report` | One file | No | Leave empty to retain the earlier report |
| Reason for correction | `EquipmentWork.correction_reason` | Up to 2,000 characters | Yes | Why the earlier entry needs correcting |
| Expected revision (hidden) | `Equipment.revision` | Integer | Yes | Equipment version opened |

## Rules and hidden logic

After lab registration, a replacement staff member must be active and assigned here. You can keep the person named on the earlier entry.

The server checks the equipment revision, that the prior entry is current and belongs to this instrument, and that a previous requirement is retained. An already corrected entry redirects to the newer record with a warning. The work needs a time up to now, a description and exactly one performer. Invalid or stale submissions return 422. The upload limits, checksum and download rules are the same as on **Record maintenance or repair**. A request above the request size limit returns 413.

Saving raises the equipment revision and records `equipment.work_corrected` with both versions, the actor and reason. There is no second signature. Fitness uses the latest corrected information for that work. Earlier uses keep their evidence. Out-of-service equipment still requires a signed return.

## Related pages

- Equipment record
- Maintenance or repair entry
- Record maintenance or repair
