---
title: Correct the colonies or positive tubes
urls: analytical:plates_correct
views: analytical.plates.plates_correct
templates: analytical/form.html, analytical/_summary.html
models: analytical.AnalyticalTest, analytical.Observation, analytical.PlateSet, core.AuditEvent
reviewed: 2026-12-15
summary: Correct the colonies of a replicate counted on plates, or the positive tubes of a most probable number. The system calculates a new linked count; the first reading and the original count stay on the record.
---

## Common tasks
### Correct the colonies of a replicate
1. On the test record select [[Correct colonies]] on the replicate's row.
2. Change the colonies that were wrong. The fields start with the current colonies.
3. Check [[Original record]], explain the change in [[Reason for correction]] and select [[Correct the count]].
### Correct the positive tubes of a most probable number
1. On the test record select [[Correct positive tubes]] on the replicate's row.
2. Change the [[Positive tubes]] of the dilutions that were misread. The fields start with the current reading.
3. Check [[Original record]], explain the change in [[Reason for correction]] and select [[Correct the count]].
### Leave the count as it is
1. Select [[Cancel]]. Nothing is changed.
## Good to know
- A count is corrected only through its colonies or positive tubes. The count itself is never typed.
- The original count and the first reading stay visible; the correction is a new linked row.
- A replicate that has been corrected cannot be corrected again from the old row; correct the current one.
- The correction is calculated by the rule frozen on the test. On plates it can turn an estimated count ("est. N") into a counted one, or the reverse.
- If the new reading gives no count, such as every tube positive, the correction is refused: a counted replicate keeps a count.

## Purpose

Corrects the colonies of a replicate that was counted on plates, or the positive tubes of a replicate that is a most probable number, while the test is open. The count is calculated again from the corrected reading with the approved plate count.

## Who can use it

- Sign-in required. **Analyst** role only; others receive 403 Forbidden.
- Before saving, the system checks again that your account is active and you still have the analyst role.
- The **Correct colonies** link (**Correct positive tubes** for a most probable number) shows on current replicates of a test counted on plates or tubes to analysts while the test is open for work, in place of Correct. The server repeats every check.
- A replicate that cannot be corrected redirects to the test record with a warning (see Rules).

## Layout

- **Breadcrumbs**: Testing, the subject, the test number, "Correct colonies" ("Correct positive tubes"). Title: "Correct the colonies of replicate N ·" ("Correct the positive tubes of replicate N ·") and the test number.
- **Record card**: the test facts, Count being corrected, Colonies being corrected (Positive tubes being corrected, for example "1 in 10, 1 mL × 3 tubes: 3 positive; ...") and Original record.
- **Form sections**: one per dilution, with a field per plate or one Positive tubes field; "Correction" (Original record, Reason for correction).
- **Buttons**: **Cancel** and **Correct the count**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Correct the count** | The page opens | Analyst | Adds a linked observation calculated from the corrected reading; shows "Correction recorded; the original count is preserved." and returns to the test record |
| **Cancel** | Always | Analyst | Returns to the test record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Plate 1, Plate 2, ... (by dilution) | `Observation.inputs` | Text, max 8: a whole number from 0 to 100000, or TNTC | Yes, on plates | "Colonies counted, or TNTC when too crowded to count." Initially the colonies of the current count. |
| Positive tubes (one per dilution) | `Observation.inputs` (`positive`) | Whole number, 0 to the tubes of that dilution | Yes, for tubes | "0 to T: the tubes showing what the method looks for." Initially the positive tubes of the current count. |
| Original record | `Observation.raw_reference` | Text, max 200 | Yes | Initially the current record's reference. Help: "Worksheet or plate photographs holding the original count." ("Worksheet or tube photographs holding the original reading."). |
| Reason for correction | `Observation.reason`, `AuditEvent.reason` | Text, max 2000 | Yes | "The original count stays visible in the record." |

## Rules and hidden logic

- Check the sample unit number before correcting. Only this unit’s reading changes, and its original record remains.

- **Refusals** (warning, back to the test record): "This replicate was not counted on plates or in tubes."; "This test is not accepting observations." and the supplier-result, contract laboratory or "This test is not counted on plates." refusals; "This replicate has already been corrected." The test must be Open.
- **Calculation**: the plates or tubes keep their dilutions, volumes and numbers; only the colonies or positive tubes change. The same rules as reading apply, by the rule (harmonised, weighted mean or most probable number) of the plate count frozen on the test, so a correction can turn an estimated count ("est. N", from plates below the counting range) into a counted one and the reverse. A corrected most probable number keeps its new confidence limits and rarity, shown on the test record; this page shows no rarity warning. The temperature and the plates or tubes themselves are not changed.
- **Validations** (status 422, nothing saved): "Record where the original observation is kept."; the colonies or positive tubes messages of the reading page (colonies digits 0-9 only); a blank reason; and, when the corrected reading gives no count, the reason followed by "A replicate that was counted keeps a count; if the plates cannot be counted, quality records that the test cannot be completed." ("... if the tubes cannot be counted ..."). For tubes the reason is the every-tube-positive message.
- **Bench check**: your qualification for the method is checked at the bench (a refusal shows as "Refused: ..." and saves nothing); the incubator and lots stay those relied on when the plates or tubes went in.
- **Effect**: in one transaction the correction is stored with the same replicate number, the test and lot or pull revisions rise by 1 and `observation.corrected` is audited with the earlier and the new value and inputs (colonies or positive tubes). The first reading of the plates or tubes is never changed.
- Submission and review calculate every count again from its plates or tubes and refuse a count that no longer agrees with them.
- **Count with an isolate**: a correction that leaves a count in CFU with no replicate showing colonies is refused when an isolate was picked from it ("LI-n was picked from this count: it keeps a replicate that shows colonies. A count corrected to no growth would leave the isolate without the colonies it came from."); nothing is saved. A most probable number is not a count in CFU, so this does not apply to it.

## Related pages

- Test record (return target).
- Read the plates or tubes, Plates or tubes into the incubator.
