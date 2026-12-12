---
title: Correct monitoring reading
urls: monitoring:reading_correct
views: monitoring.views.reading_correct
templates: catalog/form.html
models: monitoring.Reading, monitoring.Sample, monitoring.LimitLine, monitoring.Isolate, core.AuditEvent
reviewed: 2026-12-02
summary: Correct a recorded reading of a monitoring sample before it is reviewed. Analyst only. A new reading replaces the old one with your reason; the original stays and the new value is judged again.
---

## Common tasks

### Correct a reading

1. Check the [[Recorded reading]] shown.
2. Change [[Reported as]] or [[Value]], enter the [[Reason for the correction]] and select [[Save correction]].

### Leave the reading as it is

1. Select [[Cancel]]. Nothing changes.

## Good to know

- The original reading stays on the sample, marked Corrected. The corrected value is judged again against the limits frozen on the sample.
- You cannot correct a reading an investigation covers, as an excursion, a trend alert or part of a covered alert's pattern. Record what was found in the investigation instead.
- A count an isolate was taken from cannot be corrected to no growth: less than any value, or exactly 0.
- After the sample is reviewed no reading changes.
- Correcting a reading makes you one of the sample's data authors: you cannot review it.

## Purpose

Replaces a current reading of a sample awaiting review with a corrected one.

## Who can use it

- Sign-in required. **analyst** role only; others, including admin alone, receive 403.
- A sample that is not awaiting review returns to the sample with "MS-n is reviewed: its readings no longer change." A reading that does not belong to the sample gives 404.

## Layout

- **Header**: title "Correct reading · MS-n" and an introduction: "The reading recorded stays on the sample, marked as corrected; the corrected value is judged again against the limits. A reading an investigation covers is not corrected: the investigation records what was found."
- **Record** panel: Sample, Parameter, Recorded reading.
- **Form sections**: Corrected reading (Reported as, Value, filled with the recorded reading; the help under Value gives the limits in words) and Change control (Reason for the correction), with a hidden expected revision. Buttons **Cancel** (to the sample) and **Save correction**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Save correction** | Sample awaiting review | Analyst | Adds the corrected reading; message "Reading of MS-n corrected."; returns to the sample |
| **Cancel** | Always | Analyst | Returns to the sample |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reported as | `Reading.qualifier` | =, <, > | No | How the value is reported |
| Value | `Reading.value` | Decimal, up to 8 places, in the parameter's unit | Yes | The corrected value. A count takes whole numbers of 0 or more and is never "< 0" |
| Reason for the correction | `Reading.reason` | Text, max 2000 | Yes | Stored with the correction and in the audit event |
| Expected revision (hidden) | `Sample.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Checks on saving** (under the sample's lock): the sample is not reviewed; the revision is unchanged ("Record changed. Reload before saving."); the reading was not corrected already ("This reading was corrected already: correct the latest one."); no investigation covers it, as an excursion or as a trend alert ("An investigation covers this reading: record what was found in the investigation."); "Nothing was changed." when the qualifier and value equal the recorded ones; for a correction to no growth (reported as <, or equal to 0) of a count an isolate was taken from, "IS-n was taken from this count: a correction cannot report no growth."; "A reason is required."
- **Effect**: a new reading is stored that replaces the old one, with its level worked out against the same limits; the sample's revision rises by 1; audit event `monitoring_reading.corrected` records both readings with your reason. If the old reading was an excursion it leaves the excursion list and the new one enters it when beyond a level.
- **Database guards**: a reading never changes or is deleted, and a correction to no growth of a count an isolate was taken from is refused ("A count an isolate was taken from is not corrected to no growth").

## Related pages

- Monitoring sample record
- Record readings
