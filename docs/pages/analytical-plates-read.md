---
title: Read the plates or tubes
urls: analytical:plates_read
views: analytical.plates.plates_read
templates: analytical/form.html, analytical/_summary.html
models: analytical.AnalyticalTest, analytical.PlateSet, analytical.Observation, core.AuditEvent
reviewed: 2026-12-15
summary: Enter each plate's colonies, or the positive tubes of each dilution for a most probable number, and the incubator temperature within the reading window. The system calculates the count, or keeps them as not countable.
---

## Common tasks
### Read the plates and record the count
1. On the test record select [[Read]] in the row of the plates. It shows once the reading window is open.
2. Enter the colonies of each plate, or TNTC for a plate too crowded to count.
3. Enter the [[Incubator temperature]] and where the original count is kept in [[Original record]].
4. Select [[Record the reading]]. The replicate shows the calculated count.
### Read the tubes of a most probable number
1. On the test record select [[Read]] in the row of the tubes. It shows once the reading window is open.
2. For each dilution enter the [[Positive tubes]], then the [[Incubator temperature]] and the [[Original record]].
3. Select [[Record the reading]]. The replicate shows the MPN; a warning asks you to check an outcome expected extremely rarely.
### Keep plates or tubes as not countable
1. Check what you entered. When the refusal says no count can be calculated and the reading is right, tick [[Keep the plates as not countable]] or [[Keep the tubes as not countable]].
2. Give the [[Reason or note]] and select [[Record the reading]].
## Good to know
- Plates and tubes can be read only inside the window the method approves, counted from the server's time. After it closes they can only be set aside.
- Plates give a whole count: the harmonised rule uses one dilution, the weighted mean the plates in range, or "est. N" from plates below it. No colony anywhere gives "<" a value.
- Tubes give the most probable number to two significant figures. No positive tube gives "<" a value; every tube positive gives no count, so you keep the tubes as not countable.
- Plates or tubes kept as not countable give no result for that replicate; quality then records that the test cannot be completed.
- Reading makes you an author of the test's data, so you cannot review it.

## Purpose

Reads the plates or tubes of one replicate: each plate's colonies, or for a most probable number the positive tubes of each dilution, and the incubator temperature at the reading. When the reading gives a count, the replicate is recorded as an observation linked to the plates or tubes; when it gives none, they can be kept as not countable with the reading and a reason.

## Who can use it

- Sign-in required. **Analyst** role only; others receive 403 Forbidden. Any analyst may read plates or tubes another analyst recorded.
- Before saving, the system checks again that your account is active and you still have the analyst role.
- The **Read** link shows in the Plates (or Tubes) panel of the test record to analysts while they are incubating and the window is open. The server repeats the checks.
- A page that cannot be used redirects to the test record with a warning (see Rules).

## Layout

- **Breadcrumbs**: Testing, the subject, the test number, "Read plates" ("Read tubes"). Title: "Read the plates of replicate N ·" ("Read the tubes of replicate N ·") and the test number.
- **Record card**: the test facts, then Replicate, Medium, Dilutions plated ("1 in 10, 1 mL × 2 plates; ...") or, for tubes, Dilutions inoculated ("1 in 10, 1 mL × 3 tubes; ..."), Incubator (asset, temperature and time the plates or tubes went in), Read between (two times) and How it is counted (a sentence for the method's rule, then "In <unit>."). For tubes it reads "The most probable number: the concentration that makes the positive tubes seen at each dilution most likely, rounded to two significant figures. With no positive tube, less than the MPN of one positive tube; with every tube positive, no count is calculated."
- **Form sections**: on plates, one per dilution, "Dilution <1 in N or undiluted> · V mL on each plate", with a field per plate; for tubes, one per dilution, "Dilution <1 in N or undiluted> · V mL in each of T tubes", with one Positive tubes field. Then "Reading" (Incubator temperature, Original record); "When no count can be calculated" (Keep the plates as not countable or Keep the tubes as not countable, Reason or note).
- **Buttons**: **Cancel** and **Record the reading**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record the reading** | The page opens | Analyst | A count: shows "Plates read: replicate N is <value> <unit>." ("Tubes read: ..."). For tubes whose outcome has rarity category 3 it also warns "The positive tubes of replicate N are an outcome expected extremely rarely at its MPN (rarity category 3). Check the dilutions and the reading; the reviewer sees the rarity with the count." Not countable: shows "Plates of replicate N kept as not countable. That replicate gives no result; quality records that the test cannot be completed." ("Tubes of replicate N ..."). All return to the test record |
| **Cancel** | Always | Analyst | Returns to the test record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Plate 1, Plate 2, ... (by dilution) | `PlateSet.counts` | Text, max 8: a whole number from 0 to 100000, or TNTC | Yes, on plates | "Colonies counted, or TNTC when too crowded to count." A TNTC plate keeps its dilution from being counted. |
| Positive tubes (one per dilution) | `PlateSet.counts` | Whole number, 0 to the tubes of that dilution | Yes, for tubes | "0 to T: the tubes showing what the method looks for." Stored as one number per dilution. |
| Incubator temperature | `PlateSet.temperature_out` | Decimal, 1 decimal place, °C | Yes | "As the incubator shows it, in °C." Must be inside the approved range. |
| Original record | `Observation.raw_reference`, `PlateSet.raw_reference` | Text, max 200 | Yes | "Worksheet or plate photographs holding the original count." ("Worksheet or tube photographs holding the original reading."). Kept with the plates or tubes also when they are not countable. |
| Keep the plates as not countable / Keep the tubes as not countable | — | Checkbox | No | Plates: "Only when the colonies give no count. The replicate then gives no result." Tubes: "Only when every tube is positive, which gives no count. The replicate then gives no result." |
| Reason or note | `Observation.reason`, `PlateSet.note` | Text, max 2000 | When not countable | "Required when the plates are kept as not countable." ("... the tubes ..."). Also the audit reason; default "Plates read." or "Tubes read." |

## Rules and hidden logic

- Check the sample unit number. The result belongs to that unit alone. The test outcome requires all units.

- **When it opens**: the plates or tubes are incubating and the test accepts work (same refusals as Plates or tubes into the incubator, except the batch and replicate count). Otherwise a warning: "These plates were already read, found not countable or set aside."; "These plates are read from <time>, after N hours of incubation."; "The reading window of these plates closed at <time>, N hours after they went in. Set them aside, giving the reason." For tubes the same messages say "These tubes" and "these tubes".
- **Calculation by the weighted mean**: the colonies of every plate in the counting range (both ends included), of any dilution, are added and divided by the product those plates received (volume on each plate ÷ its factor), rounded to two significant figures by the third digit (6 to 9 up, 0 to 4 down, 5 up when the second digit is odd, down when even; below 100 the count stays whole). Plates outside the range are kept but not used while any plate is in range. With none in range and none too crowded to count, the plates below it give an estimated count, at least 1 when they show colonies: "est. N" on the replicate, and the test's reportable result reads "est. N" too. The summary and record store the plates used, the colonies and the product.
- **Calculation by the harmonised rule**: a dilution can be counted when each plate shows fewer colonies than the method's limit. Of those, the one with the highest mean is used (the least diluted if equal): mean of its plates times its factor, divided by the volume on each plate, rounded half up. The calculation, the dilution used and the exact mean are stored on the observation and shown on the test record.
- **No colony**: under either rule, when every dilution can be counted (weighted mean: every plate shows no colony) and none shows a colony, the result is "<" the count one colony would give on a plate of the dilution holding the most product (the smallest factor divided by volume; the smaller factor if equal), rounded up. When the countable plates show none while another dilution is too crowded, no count is calculated.
- **No count (weighted mean)**: no result when every plate is above the counting range or too crowded ("No plate can be counted: each shows more than H colonies or is too numerous to count."), or when no plate is in the range and some are above it or too crowded ("No plate shows L to H colonies and some are too crowded to count, so the plates below the counting range cannot estimate the count."). Then the plates can be kept as not countable.
- **No count (plates)**: without the box the refusal reads "No dilution can be counted: each has a plate with L colonies or more, or too numerous to count." (or the no-colony case) followed by "Check the colonies. If they are right, keep the plates as not countable, giving the reason." With the box ticked on plates that do give a count: "These plates give a count; they are not kept as not countable."
- **Calculation of the most probable number**: each tube holds the volume ÷ the factor of its dilution, in g or mL of product. The MPN is the concentration that makes the positive tubes seen at each dilution most likely (maximum likelihood, as in the FDA Bacteriological Analytical Manual, Appendix 2), rounded half up to two significant figures, in the specification's unit (MPN/g or MPN/mL). For example 3, 1 and 0 positive of 3 tubes at 1 in 10, 1 in 100 and 1 in 1000 (1 mL each) give 43.
- **No positive tube**: the result is "<" the lowest MPN of an outcome with one positive tube, for example "<3.0" for the dilutions above.
- **Confidence limits and rarity**: the observation keeps the unrounded MPN (six figures), approximate 95 % confidence limits (normal approximation to the logarithm of the MPN, so they can differ from the manual's tables) and the rarity index of the outcome with its category: 1 from 0.05 (expected often), 2 from 0.01 (only rarely), 3 below 0.01 (extremely rarely; check the dilutions and the reading). Category 3 adds the warning above. All of these show in the replicate's calculation on the test record.
- **Every tube positive**: no count. Without the box the refusal reads "Every tube is positive, so the most probable number has no upper bound: the tubes show more than X per g or mL, the MPN with one tube negative. Inoculate further dilutions." followed by "Check the positive tubes. If they are right, keep the tubes as not countable, giving the reason." With the box ticked on tubes that give a count: "These tubes give a count; they are not kept as not countable."
- **Validations** (status 422, nothing saved): "Record where the original observation is kept."; "Dilution 1 in 10, plate 1: enter the colonies counted as a whole number, or TNTC when the plate is too crowded to count."; "... at most 100000 colonies."; for tubes, "Dilution 1 in 10: 0 to T tubes are positive." from the server; "Give the reason the plates are kept as not countable." ("... the tubes ..."); the temperature refusal "The incubator read T °C when the plates were read; the method incubates at <range>." ("... when the tubes were read ..."); a count the specification cannot accept. Colonies are ASCII digits only; other characters are refused with the same message.
- **Bench check**: every reading, including plates or tubes kept as not countable, checks your qualification for the method at the bench; a refusal shows as "Refused: ...", rolls everything back and is audited by the bench. The incubator and lots are those relied on when the plates or tubes went in. The evidence is kept on the set (and on the observation).
- **Effect (count)**: the set ends as Read with the first reading (each plate's colonies, or the positive tubes of each dilution), the observation is stored for the same replicate linked to it with its inputs (for tubes each dilution's `factor`, `volume`, `tubes` and `positive`), the test revision and the lot or pull revision rise by 1, and `plates.read` is audited with the reading, temperature, calculation and evidence.
- **Effect (not countable)**: the set ends as Not countable with the reading, your reason, the original record and the bench evidence, and `plates.not_countable` is audited with the same details as `plates.read` (set, replicate, reading, temperature, original record, evidence) except the observation. The test record treats the test as outside the limits when the least crowded plates of a dilution already show more than the upper limit, or when every tube is positive and the MPN with one tube negative reaches the upper limit ("tubes of replicate N: every tube positive, more than X <unit>, not countable").
- Plates and tubes that were read are never changed; correct the reading on the Correct the colonies or positive tubes page.

## Related pages

- Test record (return target).
- Plates or tubes into the incubator, Set aside the plates or tubes, Correct the colonies or positive tubes.
- Record that a test cannot be completed.
