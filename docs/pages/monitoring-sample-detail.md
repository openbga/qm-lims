---
title: Monitoring sample record
urls: monitoring:sample_detail
views: monitoring.views.sample_detail
templates: ops/record.html
models: monitoring.Sample, monitoring.Reading, monitoring.Isolate, monitoring.Identification, monitoring.LimitLine, monitoring.Limits, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-14
summary: One monitoring sample: where and when it was taken, the limits that judge it, each reading with its judgement and any investigation, signature and history. Analysts record readings; a reviewer signs the review.
---

## Common tasks

### Record the readings

1. Select [[Record readings]]. It shows to analysts while the sample awaits readings.
2. Enter the values on the form that opens. Parameters left empty can be added later with [[Add readings]], until the sample is reviewed.

### Correct a reading

1. Select [[Correct]] in the reading's row. It shows to analysts while the sample awaits review and no investigation covers the reading.

### Review the sample

1. Check the readings and their judgement.
2. Select [[Review sample]] and sign with your PIN on the page that opens. It shows to reviewers.

### Record an isolate

1. Select [[Record isolate]] when a count in CFU shows growth. It shows to analysts once readings are recorded.
2. Choose the count, describe the colony and save. Identify it from the isolate's page.

### Investigate its excursions and trend alerts

1. Select [[Investigate excursions]], or [[Investigate trend alerts]] when only alerts wait. It shows to quality while a reading is beyond a level or limit, or broke a trend rule, with no investigation.

## Good to know

- Each reading is judged once, when recorded, against the alert level and action limit of the version frozen on the sample. A value on a level or limit is within it.
- A reading entered as "<" or ">" is treated cautiously: less than v meets a not-more-than limit if v is within it, and more than v never does.
- A reading that completes the pattern of a trend rule of the sample's limits version raises a trend alert. The Trend alerts section shows what each rule found and which samples it counted.
- A correction replaces a reading and the original stays, marked Corrected. A reading an investigation covers, or one an isolate was taken from (to no growth), is not corrected.
- You cannot review a sample you took, logged, recorded readings of or corrected. The page shows the reason in place of the button.

## Purpose

Shows one sample with its readings and leads to recording, correcting, reviewing and investigating.

## Who can use it

- Sign-in required. Viewing: analyst, reviewer, quality, admin or auditor; others receive 403.
- **Record readings**, **Record isolate**, **Add readings** and **Correct** show to the analyst role; **Review sample** to the reviewer role; **Investigate excursions** and **Investigate trend alerts** to the quality role. The server checks the role again on each page.

## Layout

- **Header**: "Monitoring sample MS-n · CODE", the state (Awaiting readings, Awaiting review, Reviewed), the identifier, "Revision N" and the action buttons.
- **Notice**: "Beyond the action limit" (red) with the number of readings beyond the action limit and beyond the alert level; "Beyond the alert level" (amber); "Trend alert" (amber; "N readings broke a trend rule of its limits version: quality looks into the trend.") when no reading is beyond a level or limit; or "No reading" (amber) with why there is none.
- **Details**: Point (link, with the name beneath), Area, Taken, Taken by, Occupancy, Limits (link to the version, with its classification beneath), Note, Logged by, Logged, and when readings exist Readings recorded by and Readings recorded, when there is no reading Why there is no reading, and when reviewed Reviewed.
- **Readings**: Parameter (with its limits in words beneath), Reading, Judgement, Investigation, Recorded (with the reason of a correction beneath), By, Correct. A note "Not read: ..." names parameters not yet read. Empty: "No reading yet."
- **Trend alerts** (when a reading of this sample raised one): Parameter, Reading, Taken, Rules broken, Samples counted, Investigation ("Not investigated" or the investigation).
- **Isolates** (when the sample has isolates, or an analyst can record one; the note "Colonies picked from the plates for identification."): Isolate (IS-n link), Picked from, Colony, Organism ("Not identified yet" until identified, with how far beneath), State (Awaiting identification, Awaiting review, Identified). Picked from and Colony give way first on narrow screens. Empty: "None."
- **Signatures** and **History**: the review signature and the audit events of the sample.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record readings** | Awaiting readings, some parameter unread, no "no reading" recorded | Analyst | Opens the readings form; primary button |
| **Add readings** | Awaiting review, some parameter unread | Analyst | Opens the readings form for the parameters not yet read |
| **Review sample** | Awaiting review, you took, logged or recorded none of it | Reviewer | Opens the signed review page; primary button |
| The reason "You took, logged or recorded readings of this sample; another reviewer reviews it." | Awaiting review, reviewer, review refused | Reviewer | Shown in place of the review button |
| **Record isolate** | A current count in CFU shows growth (more than a value, or equal to a value above 0), the sample has readings | Analyst | Opens the Record isolate form |
| **Investigate excursions** | A current reading is beyond a level or limit with no investigation | Quality | Opens the New investigation form with this point's excursions and trend alerts ticked |
| **Investigate trend alerts** | A trend alert of the sample is not investigated and no excursion is | Quality | Opens the New investigation form with this point's trend alerts ticked |
| **Correct** (in a row) | Awaiting review, the reading is current and no investigation covers it, as an excursion, a trend alert or part of a covered trend alert's pattern | Analyst | Opens the Correct reading form |
| Isolate number (in the Isolates section) | Each isolate | Any viewer | Opens the isolate |
| Point, Limits, investigation links | Where shown | Any viewer | Open that record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Taken, Taken by, Occupancy | `Sample.taken_at`, `taken_by`, `occupancy` | Date and time, person, label | — | When and by whom, and the state of the area |
| Limits | `Sample.limits` | vN | — | The version frozen on the sample when it was logged |
| Note | `Sample.note` | Text | — | Anything a reviewer needs |
| Logged by, Logged | `logged_by`, `logged_at` | Person, date and time | — | Who logged it and when |
| Readings recorded by, Readings recorded | `readings_by`, `readings_at` | Person, date and time | — | Who recorded the first readings, and when |
| Why there is no reading | `no_reading` | Text | — | Shown when no reading could be made |
| Reviewed | `reviewed_at` | Date and time | — | When the review was signed |
| Reading | `Reading.qualifier`, `value` | Optional < or >, decimal, unit | — | The value as reported |
| Judgement | `Reading.level` | Within the limits, Beyond the alert level, Beyond the action limit, Corrected | — | Worked out once when the reading was recorded; Corrected marks a reading a later one replaces |
| Investigation | `Covered.investigation` | EI-n link or "Not investigated" | — | The investigation that covers an excursion |
| Recorded, By | `Reading.recorded_at`, `recorded_by` | Date and time, person | — | With the reason beneath for a correction |
| Rules broken, Samples counted | `CoveredTrend.findings` | Text, MS-n list | — | What each rule found (the whole run or count) and the samples of the pattern the rule asks for (its last N), oldest first |

## Rules and hidden logic

- **State shown**: Awaiting readings until readings or "no reading" are recorded; then Awaiting review; Reviewed once the review is signed.
- **Current readings**: those no correction replaces. Notices, the sample list and excursions count only current readings.
- **Judgement**: "Beyond the action limit" when the reading does not meet the action limit; otherwise "Beyond the alert level" when it does not meet the alert level; otherwise "Within the limits". A value equal to a level or limit meets it.
- **Trend alerts**: those the rules raise as the record stands for readings of this sample, and those an investigation covers. A correction or a later reading can change an alert no investigation covers.
- **Immutability**: once reviewed, readings and the sample never change; the database refuses changing or deleting readings and reviewed samples.

## Related pages

- Monitoring point record
- Limits record
- Record readings, Correct reading, Review sample
- Record isolate, Isolate record (each isolate)
- [Isolates](/monitoring/isolates/)
- New investigation
- [Monitoring samples](/monitoring/samples/)
