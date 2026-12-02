---
title: Record isolate
urls: monitoring:isolate_new
views: monitoring.isolate_views.isolate_new
templates: catalog/form.html
models: monitoring.Isolate, monitoring.Sample, monitoring.Reading, monitoring.LimitLine, core.AuditEvent
reviewed: 2026-12-02
summary: Record a colony picked from the plate of a monitoring sample for identification, naming the count in CFU it came from and what the colony looks like. Analyst only.
---

## Common tasks

### Record an isolate

1. Under [[Picked from]], choose the count whose plate the colony came from.
2. Describe the [[Colony]] so it can be told apart from the others picked.
3. Select [[Record isolate]]. The isolate opens; record its identification from there.

### Record several isolates

1. Record one isolate, then select [[Record isolate]] again on the sample for the next colony.

## Good to know

- Only a count in CFU whose current reading shows growth (more than a value, or a value above 0) offers an isolate. With none, you return to the sample with a message.
- You can record isolates of a sample awaiting review or already reviewed. A sample without readings has none to pick from.
- Once an isolate is taken from a count, that count cannot be corrected to no growth.
- You record the isolate only. What it was identified as is recorded later and reviewed by someone else.

## Purpose

Records an isolate of a sample: the count it was picked from and the colony's appearance.

## Who can use it

- Sign-in required. **analyst** role only; others, including admin alone, receive 403.
- A sample with no count in CFU that shows growth returns to the sample with "MS-n has no count in CFU that shows growth: there is nothing to pick an isolate from." An unknown sample gives 404.

## Layout

- A form dialog (a plain page without JavaScript), title "Record isolate · MS-n". Breadcrumbs (Monitoring, Samples, MS-n, Record isolate). Introduction: "Record each colony picked for identification, one isolate at a time. Record what it was identified as from the isolate's page once the result is in."
- **Record** panel: Sample, Point (code and area), Taken.
- **Form section** Isolate: Picked from, Colony. The note "What you record is kept in the audit trail under your name." Buttons **Cancel** (to the sample) and **Record isolate**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record isolate** | Always | Analyst | Records; message "IS-n recorded from MS-n."; opens the isolate |
| **Cancel** | Always | Analyst | Returns to the sample |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Picked from | `Isolate.line` | One choice of the sample's counts that show growth, as "Parameter: reading unit" | Yes | The count whose plate the colony was picked from. Preselected when there is only one |
| Colony | `Isolate.colony` | Text | Yes | What the colony looks like on the plate (size, colour, shape, surface) |

## Rules and hidden logic

- **Offered counts**: current readings of the sample that are counts in CFU and show growth: reported as "more than" a value, or equal to a value above 0.
- **Checks on saving** (under the sample's lock): "Describe the colony."; the sample has readings ("MS-n has no readings: an isolate is taken from a count that shows growth."); the chosen count still shows growth ("Choose a count in CFU of this sample that shows growth.").
- **Effect**: one transaction stores the isolate at revision 1 and writes audit event `monitoring_isolate.recorded` with the isolate and the reading it came from. The recorder is one of the data authors who cannot review its identification or conclude an investigation covering the sample.
- **Database guards**: an isolate is never deleted or changed (only its revision rises), and is refused unless taken from a growth count in CFU of the sample's limits version.

## Related pages

- Monitoring sample record
- Isolate record (after saving)
- [Isolates](/monitoring/isolates/)
