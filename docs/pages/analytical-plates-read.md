---
title: Read the plates
urls: analytical:plates_read
views: analytical.plates.plates_read
templates: analytical/form.html, analytical/_summary.html
models: analytical.AnalyticalTest, analytical.PlateSet, analytical.Observation, core.AuditEvent
reviewed: 2026-12-03
summary: Enter the colonies of each plate of one replicate and the incubator temperature, within the method's reading window. The system calculates the count, or keeps the plates as not countable.
---

## Common tasks
### Read the plates and record the count
1. On the test record select [[Read]] in the row of the plates. It shows once the reading window is open.
2. Enter the colonies of each plate, or TNTC for a plate too crowded to count.
3. Enter the [[Incubator temperature]] and where the original count is kept in [[Original record]].
4. Select [[Record the reading]]. The replicate shows the calculated count.
### Keep plates as not countable
1. Check the colonies you entered. When the refusal says no dilution can be counted and the colonies are right, tick [[Keep the plates as not countable]].
2. Give the [[Reason or note]] and select [[Record the reading]].
## Good to know
- Plates can be read only inside the window the method approves, counted from the server's time. After it closes the plates can only be set aside.
- The harmonised rule uses one dilution and rounds half up. The weighted mean adds the plates in the counting range and rounds to two significant figures. A count is whole.
- With no plate in the counting range and none too crowded, plates below it give an estimated count, "est. N" (at least 1), as does the test's result. No colony on any plate gives "<" a value.
- Plates kept as not countable give no result for that replicate; quality then records that the test cannot be completed.
- Reading makes you an author of the test's data, so you cannot review it.

## Purpose

Reads the plates of one replicate: each plate's colonies and the incubator temperature at the reading. When the colonies give a count, the replicate is recorded as an observation linked to the plates; when they give none, the plates can be kept as not countable with the colonies and a reason.

## Who can use it

- Sign-in required. **Analyst** role only; others receive 403 Forbidden. Any analyst may read plates another analyst recorded.
- The **Read** link shows in the Plates panel of the test record to analysts while the plates are incubating and the window is open. The server repeats the checks.
- A page that cannot be used redirects to the test record with a warning (see Rules).

## Layout

- **Breadcrumbs**: Testing, the subject, the test number, "Read plates". Title: "Read the plates of replicate N ·" and the test number.
- **Record card**: the test facts, then Replicate, Medium, Dilutions plated ("1 in 10, 1 mL × 2 plates; ..."), Incubator (asset, temperature and time the plates went in), Read between (two times) and How it is counted (a sentence for the method's rule, then "In <unit>.").
- **Form sections**: one per dilution, "Dilution <1 in N or undiluted> · V mL on each plate", with a field per plate; "Reading" (Incubator temperature, Original record); "When no count can be calculated" (Keep the plates as not countable, Reason or note).
- **Buttons**: **Cancel** and **Record the reading**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record the reading** | The page opens | Analyst | A count: shows "Plates read: replicate N is <value> <unit>." Not countable: shows "Plates of replicate N kept as not countable. That replicate gives no result; quality records that the test cannot be completed." Both return to the test record |
| **Cancel** | Always | Analyst | Returns to the test record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Plate 1, Plate 2, ... (by dilution) | `PlateSet.counts` | Text, max 8: a whole number from 0 to 100000, or TNTC | Yes | "Colonies counted, or TNTC when too crowded to count." A TNTC plate keeps its dilution from being counted. |
| Incubator temperature | `PlateSet.temperature_out` | Decimal, 1 decimal place, °C | Yes | "As the incubator shows it, in °C." Must be inside the approved range. |
| Original record | `Observation.raw_reference`, `PlateSet.raw_reference` | Text, max 200 | Yes | "Worksheet or plate photographs holding the original count." Kept with the plates also when they are not countable. |
| Keep the plates as not countable | — | Checkbox | No | "Only when the colonies give no count. The replicate then gives no result." |
| Reason or note | `Observation.reason`, `PlateSet.note` | Text, max 2000 | When not countable | "Required when the plates are kept as not countable." Also the audit reason; default "Plates read." |

## Rules and hidden logic

- **When it opens**: the plates are incubating and the test accepts work (same refusals as Plates into the incubator, except the batch and replicate count). Otherwise a warning: "These plates were already read, found not countable or set aside."; "These plates are read from <time>, after N hours of incubation."; "The reading window of these plates closed at <time>, N hours after they went in. Set them aside, giving the reason."
- **Calculation by the weighted mean**: the colonies of every plate in the counting range (both ends included), of any dilution, are added and divided by the product those plates received (volume on each plate ÷ its factor), rounded to two significant figures by the third digit (6 to 9 up, 0 to 4 down, 5 up when the second digit is odd, down when even; below 100 the count stays whole). Plates outside the range are kept but not used while any plate is in range. With none in range and none too crowded to count, the plates below it give an estimated count, at least 1 when they show colonies: "est. N" on the replicate, and the test's reportable result reads "est. N" too. The summary and record store the plates used, the colonies and the product.
- **Calculation by the harmonised rule**: a dilution can be counted when each plate shows fewer colonies than the method's limit. Of those, the one with the highest mean is used (the least diluted if equal): mean of its plates times its factor, divided by the volume on each plate, rounded half up. The calculation, the dilution used and the exact mean are stored on the observation and shown on the test record.
- **No colony**: under either rule, when every dilution can be counted (weighted mean: every plate shows no colony) and none shows a colony, the result is "<" the count one colony would give on a plate of the dilution holding the most product (the smallest factor divided by volume; the smaller factor if equal), rounded up. When the countable plates show none while another dilution is too crowded, no count is calculated.
- **No count (weighted mean)**: no result when every plate is above the counting range or too crowded ("No plate can be counted: each shows more than H colonies or is too numerous to count."), or when no plate is in the range and some are above it or too crowded ("No plate shows L to H colonies and some are too crowded to count, so the plates below the counting range cannot estimate the count."). Then the plates can be kept as not countable.
- **No count**: without the box the refusal reads "No dilution can be counted: each has a plate with L colonies or more, or too numerous to count." (or the no-colony case) followed by "Check the colonies. If they are right, keep the plates as not countable, giving the reason." With the box ticked on plates that do give a count: "These plates give a count; they are not kept as not countable."
- **Validations** (status 422, nothing saved): "Record where the original observation is kept."; "Dilution 1 in 10, plate 1: enter the colonies counted as a whole number, or TNTC when the plate is too crowded to count."; "... at most 100000 colonies."; "Give the reason the plates are kept as not countable."; the temperature refusal "The incubator read T °C when the plates were read; the method incubates at <range>."; a count the specification cannot accept. Colonies are ASCII digits only; other characters are refused with the same message.
- **Bench check**: every reading, including plates kept as not countable, checks your qualification for the method at the bench; a refusal shows as "Refused: ...", rolls everything back and is audited by the bench. The incubator and lots are those relied on when the plates went in. The evidence is kept on the plates (and on the observation).
- **Effect (count)**: the plates end as Read with the first colonies, the observation is stored for the same replicate linked to the plates, the test revision and the lot or pull revision rise by 1, and `plates.read` is audited with the colonies, temperature, calculation and evidence.
- **Effect (not countable)**: the plates end as Not countable with the colonies, your reason, the original record and the bench evidence, and `plates.not_countable` is audited with the same details as `plates.read` (plate set, replicate, colonies, temperature, original record, evidence) except the observation. When the least crowded plates of a dilution already show more than the upper limit, the test record treats the test as outside the limits.
- Plates that were read are never changed; correct the colonies on the Correct the colonies page.

## Related pages

- Test record (return target).
- Plates into the incubator, Set aside the plates, Correct the colonies.
- Record that a test cannot be completed.
