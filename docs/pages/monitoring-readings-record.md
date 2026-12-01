---
title: Record monitoring readings
urls: monitoring:readings_record
views: monitoring.views.readings_record
templates: catalog/form.html
models: monitoring.Sample, monitoring.Reading, monitoring.LimitLine, core.AuditEvent
reviewed: 2026-12-01
summary: Record the readings of a monitoring sample, one value for each parameter measured, or why there is no reading. Analyst only. Each reading is judged once against the limits frozen on the sample.
---

## Common tasks

### Record the readings

1. Enter the [[Value]] of each parameter measured. Set [[Reported as]] to < or > when the result is less than or more than the value.
2. Leave parameters you have not read empty. Select [[Save readings]].

### Record that there is no reading

1. Enter why in [[Why there is no reading]], leave every value empty and select [[Save readings]]. It shows only before any reading.

### Add readings later

1. Open the sample and select [[Add readings]]. The form then lists only the parameters not yet read.

## Good to know

- A reading beyond an alert level or action limit is an excursion. It is worked out once and never again.
- A count is a whole number of 0 or more, and never less than 0. Less than v is judged cautiously: it meets a not-more-than limit only when v is within it.
- A parameter already read is not offered again. Correct it from the sample instead.
- A "Reported as" of < or > needs its value ("Enter the value it is reported against."). Enter either readings or why there is none, not both.

## Purpose

Records the readings of a sample, or why it has none.

## Who can use it

- Sign-in required. **analyst** role only; others, including admin alone, receive 403.
- A reviewed sample, a sample with "no reading" or a sample whose parameters are all read gives a message ("MS-n takes no further reading." or "Every parameter of MS-n is read.") and returns to the sample.

## Layout

- **Header**: title "Record readings · MS-n" (or "Add readings · MS-n" once a reading exists) and an introduction: "Enter the value of each parameter measured on this sample and leave the others empty; they can be added until the sample is reviewed. A reading beyond the alert level or the action limit is an excursion. Each reading is kept as recorded; a correction adds a reading with a reason."
- **Record** panel: Sample, Taken, Occupancy, Limits.
- **Form sections**: one for each parameter not yet read, titled with its name, unit and, where it applies only at rest or in operation, that occupancy (fields Reported as and Value, the help under Value giving the limits in words); and No reading (Why there is no reading), only while nothing is read. A hidden expected revision. Buttons **Cancel** (to the sample) and **Save readings**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Save readings** | Always | Analyst | Records; message "Readings of MS-n recorded."; returns to the sample |
| **Cancel** | Always | Analyst | Returns to the sample |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reported as | `Reading.qualifier` | =, <, > | No | Equal to the value, less than it (below what the method detects or counts) or more than it (too many to count) |
| Value | `Reading.value` | Decimal, up to 8 places, in the parameter's unit | No | The reading; empty means not read. A count takes whole numbers of 0 or more and is never "< 0" ("A count is never less than 0.") |
| Why there is no reading | `Sample.no_reading` | Text | No | The plate was lost, broken or overgrown, or the instrument failed. Leave empty when you enter readings |
| Expected revision (hidden) | `Sample.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Parameters offered**: the parameters of the frozen version that apply to the sample's occupancy (taken at any time, or the occupancy of the sample) and have no reading yet.
- **Checks on saving** (under the sample's lock): the sample is not reviewed; the revision is unchanged ("Record changed. Reload before saving."); "Enter at least one reading, or why there is none."; "Record either the readings or why there is none, not both."; no reason after a reading ("MS-n has readings: correct them instead."); a parameter already read is refused ("<name> is already recorded: correct it instead."); a count must be whole and 0 or more ("A count is a whole number, 0 or more.").
- **Judgement**: each reading is stored with its level (within, beyond the alert level, beyond the action limit) against the limits frozen on the sample. A value on a level or limit is within it; "<" and ">" values count as beyond unless they show the level is met.
- **Effect**: the first save moves the sample to Awaiting review and records you as who recorded the readings; revision rises by 1. Audit event `monitoring_sample.readings_recorded` (or `monitoring_sample.no_reading` with the reason).
- **Independence**: whoever records or corrects a reading cannot review the sample or conclude an investigation covering it.

## Related pages

- Monitoring sample record
- Correct reading
