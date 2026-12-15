---
title: Record check
urls: laboratory:check_new
views: laboratory.check_views.check_new
templates: ops/check_entry.html
models: laboratory.InstrumentCheckPlan, laboratory.InstrumentCheck, laboratory.CheckReading, laboratory.DeviceConnection
reviewed: 2026-12-15
summary: Enter a reading and the actual reference used for every point in the approved instrument check. A reading outside tolerance takes the instrument out of service immediately.
---

## Common tasks

### Record each point

1. Confirm the asset, version and expected limits.
2. Enter [[Reference used]] and [[Reading]] for each point, using the unit shown.
3. Select [[Record check]] and read the outcome on the equipment record.

### Read from a connected balance or meter

1. Enter [[Reference used]]. Select the button named for the instrument beside [[Reading]] and choose its serial port.
2. Check the value and device response. To enter the value yourself, select [[Type instead]].
3. Complete the other points and select [[Record check]].

## Good to know

- The boundary passes. One reading outside tolerance fails the entire check.
- A device reading is saved as it arrives. Cancelling the form or typing instead cannot erase a device failure.
- A pass does not put an instrument back into service. Quality must sign its return.
- An approved version can require a current passing check before work can be recorded.

## Purpose

Record an instrument check between calibrations using the approved points.

## Who can use it

Signed-in analysts only. Other roles receive 403. The instrument must have this version in force.

## Layout

A notice names the instrument and version. Each numbered point gives its reference, expected value, tolerance and unit above the entry fields.

## Actions

- **Read from** followed by the asset ID appears for a matching data connection in a browser that supports serial readings. It fills the value from the device and shows its answer.
- **Type instead** clears that selection and makes the value editable.
- **Record check** saves all points together and returns to the equipment record with the outcome. Correct invalid fields before submitting again.
- **Cancel** returns without completing the check. Device readings already taken remain.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Point | `InstrumentCheckPlan.points` | Display | — | Reference and approved limits |
| Reference used | `InstrumentCheck.readings` | Text, up to 200 characters | Each point | Actual weight, buffer or standard used |
| Reading | `readings` | Decimal in the stated unit, up to 12 whole and 8 fractional digits | Each point | Typed or read from the instrument |
| Device reading (hidden) | `CheckReading` | Record number | For a connected reading | Original answer used at this point |
| Latest check (hidden) | — | Record number | When one exists | Latest entry for this version when the form opened |

## Rules and hidden logic

- A pass after maintenance or repair can meet the check required by the work. The measurement must be later than the work. For device readings the earliest reading sets the check time.

- Each absolute difference from the expected value must be at most the tolerance. There is no rounding before comparison.
- A device must report one stable reading in the expected unit and, where supported, the configured serial number. The original answer, connection, analyst and time are retained with `instrument_check.read`. Only the same analyst can use the unchanged reading, once, at this point, on the same laboratory day and connection.
- A connected check keeps the time of its first device reading. After a later check or a change of service state, take fresh readings for a new pass. Typed checks use the time you record them.
- The server rechecks the version and latest entry. Reload the equipment record after a change. The check stores all readings, outcomes, analyst and time with `instrument_check.recorded`. No signature is required.
- A failed device reading or check takes in-service equipment out of service and records `equipment.out_of_service`. The next check falls due on the laboratory day of a pass plus the approved interval.

## Related pages

- Equipment record, Correct check and Return to service
- [Reminders](/planning/reminders/)
