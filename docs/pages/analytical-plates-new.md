---
title: Plates into the incubator
urls: analytical:plates_new
views: analytical.plates.plates_new
templates: analytical/form.html, analytical/_summary.html
models: analytical.AnalyticalTest, analytical.PlateSet, core.AuditEvent
reviewed: 2026-12-03
summary: Record the agar plates of the next replicate of a test counted on plates as they go into the incubator: the dilutions plated, the incubator and its temperature, and the equipment and lots used.
---

## Common tasks
### Record plates going into the incubator
1. On the test record select [[Plates into the incubator]].
2. Select the [[Incubator]], enter its [[Incubator temperature]] and tick any [[Other equipment used]] and [[Reagent and standard lots used]], such as the medium lot.
3. For each dilution plated enter the [[Dilution factor]], the [[Volume on each plate (mL)]] and the number of [[Plates]].
4. Select [[Record plates in the incubator]]. The test record opens and says when the plates can be read.
### Plate a product that is not diluted
1. In the first dilution row enter 1 as the [[Dilution factor]] (the product itself) and the volume plated.
2. Clear the second row, or fill it in if you also plated a dilution.
## Good to know
- A test counted on plates takes no typed result. Each replicate is recorded here, then read, and the count is calculated from the colonies.
- The reading window opens and closes by the server's clock, counted from the moment you record the plates, not from the time you enter.
- The incubator temperature must be inside the range the method approves, or nothing is saved.
- Recording the plates makes you an author of the test's data, so you cannot review it or sign that it cannot be completed.
- Once any plates were recorded here, the test cannot take a contract laboratory result.

## Purpose

Starts the next replicate of a test whose frozen method counts colonies on plates. It records what was plated and what the plates are incubated in, checked at the bench like any result, so that the plates can later be read within the method's incubation window.

## Who can use it

- Sign-in required. **Analyst** role only; others, and an administrator without the analyst role, receive 403 Forbidden.
- The **Plates into the incubator** button shows on the test record to analysts when the test accepts plates (see Rules). The server repeats every check.
- Opening the page when plates cannot be recorded redirects to the test record with a warning (see Rules).

## Layout

- **Breadcrumbs**: Testing, the lot or other subject, the test number, "Plates into the incubator". Title: "Plates of replicate N into the incubator ·" and the test number.
- **Record card**: Test, lot and sample, Specification, Acceptance, the record revision and **Plate count**: the approved procedure as one line (medium; at least N plates at each dilution; the counted clause and the rule in brackets, for example "plates with 15 to 300 colonies are counted (weighted mean of the plates in a counting range)" or "a plate is counted with fewer than 250 colonies (harmonised pharmacopoeial rule)"; incubation temperature range; reading hours after the plates go in).
- **Form sections**: "Incubation: <medium>" (Incubator, Incubator temperature, Other equipment used, Reagent and standard lots used), "Dilution 1 (least diluted)", "Dilution 2 (optional)" to "Dilution 6 (optional)", "Note".
- **Buttons**: **Cancel** and **Record plates in the incubator**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record plates in the incubator** | The page opens | Analyst | Stores the plates as incubating; shows "Plates of replicate N recorded in the incubator. Read them between <from> and <to>." and returns to the test record |
| **Cancel** | Always | Analyst | Returns to the test record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Incubator | `PlateSet.incubator` | Choice of the bench's equipment | Yes | Help: "Incubation at <range> °C." The bench checks it like any instrument; its asset number is kept. |
| Incubator temperature | `PlateSet.temperature_in` | Decimal, 1 decimal place, °C | Yes | "As the incubator shows it, in °C." Must be inside the approved range, ends included. |
| Other equipment used | `PlateSet.eligibility` | Checkboxes | When the method requires equipment | "The incubator is recorded already; select any other instrument used." Shown when the bench offers equipment or the method requires it. |
| Reagent and standard lots used | `PlateSet.eligibility` | Checkboxes | When the method requires lots | The medium and any other lots used. Shown when there are lots to choose or the method requires them. |
| Dilution factor | `PlateSet.dilutions` | Number, at least 1 (up to 10^12), up to 6 decimals | Row 1 | "10 for 1 in 10; 1 for the product itself." Six rows; a row left entirely blank is not plated. |
| Volume on each plate (mL) | `PlateSet.dilutions` | Number, above 0 and at most 1000, up to 4 decimals | Row 1 | Volume of that dilution on each plate. Initial value 1 in rows 1 and 2. |
| Plates | `PlateSet.dilutions` | Whole number, from the method's plates at each dilution to 10 | Row 1 | Help: "At least N." Initially the method's number in rows 1 and 2. Initial factors are 10 and 100. |
| Note | `AuditEvent.reason` | Text, max 2000 | No | "Optional, for example the preparation of the first dilution." Audit reason; default "Plates went into the incubator." |

## Rules and hidden logic

- **Redirects with a warning** (opening or submitting): "This test is not accepting observations." (test not Open, or its lot no longer in quarantine or its pull not open for testing); the supplier-result refusal when a supplier result stands in place of the test; "This test is not counted on plates."; the contract laboratory message when a contract laboratory reported the result ("This test holds a result reported by a contract laboratory. ..."); "Add this test to a QC batch before recording results." when the method runs in a batch and none is assigned; "Plates are recorded for every replicate of this test." when each replicate has its plates; the bench hold when no bench is configured.
- **Replicate number**: plate sets recorded so far plus 1, assigned by the server. A replicate whose plates were set aside or found not countable keeps its number and gives no result.
- **Validations**: "Give the factor, the volume and the plates of this dilution, or none." for a part-filled row; "Select the incubator."; "Each dilution is plated once; two have the same factor."; "The method plates at least N plates at each dilution (at most 10)."; the temperature refusal "The incubator read T °C as the plates went in; the method incubates at <range>." Form errors return status 422 and save nothing.
- **Bench checks**: your qualification for the method, the incubator and every other instrument and lot are checked as for any result. A refusal shows "Refused: <subject>: <reason>" and saves nothing. The evidence is kept with the plates and reused when they are read.
- **Effect**: in one transaction the plate set is stored with the server's start time, the test revision and the revision of the lot (or pull) rise by 1 and `plates.started` is audited with the dilutions, incubator, temperature and bench evidence.
- Plates cannot be edited afterwards. They end once: read, found not countable or set aside.

## Related pages

- Test record (return target; shows the Plates panel).
- Read the plates, Set aside the plates, Correct the colonies.
- Plate count of a method version (where the procedure is approved).
