---
title: Correct check
urls: laboratory:check_correct
views: laboratory.check_views.check_correct
templates: ops/check_entry.html
models: laboratory.InstrumentCheckPlan, laboratory.InstrumentCheck
reviewed: 2026-12-15
summary: Correct a recorded instrument check with a reason. The original stays visible and the correction uses the original check time and approved limits.
---

## Common tasks

### Correct an entry

1. Confirm the instrument, version, check number and time.
2. Change [[Reference used]] or [[Reading]] where needed. Check every point.
3. Give a [[Reason for correction]] and select [[Correct check]].

### Confirm the correction

1. On the equipment record, find both entries in [[Instrument checks]].
2. Read the corrected outcome and check whether the instrument is still in service.

## Good to know

- A correction uses the original version even if a new one is now in force.
- Correcting yesterday's entry does not count as a new check today.
- A failed correction takes the instrument out of service. A passing correction cannot put it back into service.

## Purpose

Add a linked replacement for a mistaken instrument check without losing the original.

## Who can use it

Signed-in analysts only. Other roles receive 403. Only an entry without a later correction offers the action.

## Layout

A notice shows the asset, version, check number and time. Each point shows the approved reference, limits and unit with the prior entries filled in. The correction reason follows.

## Actions

- **Correct check** records the replacement and opens the equipment record with the new outcome.
- **Cancel** returns without saving.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Point | `InstrumentCheckPlan.points` | Display | — | Limits from the original version |
| Reference used | `InstrumentCheck.readings` | Text, up to 200 characters | Each point | Actual reference |
| Reading | `readings` | Decimal in the stated unit, up to 12 whole and 8 fractional digits | Each point | Correct value |
| Reason for correction | `reason` | Text, up to 2000 characters | Yes | What was wrong |
| Prior entry (hidden) | `corrects` | Record number | Yes | Entry you reviewed |

## Rules and hidden logic

- A correction keeps the original check time. Correcting an earlier measurement after maintenance or repair cannot turn it into a new measurement after the work.

- If another person has corrected this entry, reload the equipment record and start from the new entry.
- Corrected values are typed. Use **Record check** for new measurements. Every point must be within its inclusive tolerance, compared exactly.
- A correction records your identity, the time, reason, original link and new outcome with `instrument_check.corrected`. No signature is required. A failure also records `equipment.out_of_service` if the instrument was in service. Earlier failures still need a signed assessment.

## Related pages

- Equipment record, Record check and Return to service
- [Equipment](/laboratory/equipment/)
