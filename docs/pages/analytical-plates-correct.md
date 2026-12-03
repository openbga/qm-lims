---
title: Correct the colonies
urls: analytical:plates_correct
views: analytical.plates.plates_correct
templates: analytical/form.html, analytical/_summary.html
models: analytical.AnalyticalTest, analytical.Observation, analytical.PlateSet, core.AuditEvent
reviewed: 2026-12-03
summary: Correct the colonies of a replicate counted on plates. The system calculates a new linked count from them; the plates as first read and the original count stay on the record.
---

## Common tasks
### Correct the colonies of a replicate
1. On the test record select [[Correct colonies]] on the replicate's row.
2. Change the colonies that were wrong. The fields start with the current colonies.
3. Check [[Original record]], explain the change in [[Reason for correction]] and select [[Correct the count]].
### Leave the count as it is
1. Select [[Cancel]]. Nothing is changed.
## Good to know
- A count is corrected only through its colonies. The count itself is never typed.
- The original count and the colonies as first read stay visible; the correction is a new linked row.
- A replicate that has been corrected cannot be corrected again from the old row; correct the current one.
- The correction is calculated by the rule frozen on the test. It can turn an estimated count into a counted one, or the reverse; an estimate reads "est. N".
- If the new colonies give no count, the correction is refused: a counted replicate keeps a count.

## Purpose

Corrects the colonies of a replicate that was counted on plates, while the test is open. The count is calculated again from the new colonies with the approved plate count.

## Who can use it

- Sign-in required. **Analyst** role only; others receive 403 Forbidden.
- The **Correct colonies** link shows on current replicates of a test counted on plates to analysts while the test is open for work, in place of Correct. The server repeats every check.
- A replicate that cannot be corrected redirects to the test record with a warning (see Rules).

## Layout

- **Breadcrumbs**: Testing, the subject, the test number, "Correct colonies". Title: "Correct the colonies of replicate N ·" and the test number.
- **Record card**: the test facts, Count being corrected, Colonies being corrected and Original record.
- **Form sections**: one per dilution, with a field per plate; "Correction" (Original record, Reason for correction).
- **Buttons**: **Cancel** and **Correct the count**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Correct the count** | The page opens | Analyst | Adds a linked observation calculated from the colonies; shows "Correction recorded; the original count is preserved." and returns to the test record |
| **Cancel** | Always | Analyst | Returns to the test record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Plate 1, Plate 2, ... (by dilution) | `Observation.inputs` | Text, max 8: a whole number from 0 to 100000, or TNTC | Yes | "Colonies counted, or TNTC when too crowded to count." Initially the colonies of the current count. |
| Original record | `Observation.raw_reference` | Text, max 200 | Yes | Initially the current record's reference. |
| Reason for correction | `Observation.reason`, `AuditEvent.reason` | Text, max 2000 | Yes | "The original count stays visible in the record." |

## Rules and hidden logic

- **Refusals** (warning, back to the test record): "This replicate was not counted on plates."; "This test is not accepting observations." and the supplier-result, contract laboratory or "This test is not counted on plates." refusals; "This replicate has already been corrected." The test must be Open.
- **Calculation**: the plates keep their dilutions and volumes; only the colonies change. The same rules as reading apply, by the rule (harmonised or weighted mean) of the plate count frozen on the test, so a correction can turn an estimated count ("est. N", from plates below the counting range) into a counted one and the reverse. The temperature and the plates themselves are not changed.
- **Validations** (status 422, nothing saved): "Record where the original observation is kept."; the colonies messages of the reading page (digits 0-9 only); a blank reason; and, when the new colonies give no count, the reason followed by "A replicate that was counted keeps a count; if the plates cannot be counted, quality records that the test cannot be completed."
- **Bench check**: your qualification for the method is checked at the bench (a refusal shows as "Refused: ..." and saves nothing); the incubator and lots stay those relied on when the plates went in.
- **Effect**: in one transaction the correction is stored with the same replicate number, the test and lot or pull revisions rise by 1 and `observation.corrected` is audited with the earlier and the new value and colonies. The first reading of the plates is never changed.
- Submission and review calculate every count again from its plates and refuse a count that no longer agrees with them.
- **Count with an isolate**: a correction that leaves a count in CFU with no replicate showing colonies is refused when an isolate was picked from it ("LI-n was picked from this count: it keeps a replicate that shows colonies. A count corrected to no growth would leave the isolate without the colonies it came from."); nothing is saved.

## Related pages

- Test record (return target).
- Read the plates, Plates into the incubator.
