---
title: Plates or tubes into the incubator
urls: analytical:plates_new
views: analytical.plates.plates_new
templates: analytical/form.html, analytical/_summary.html
models: analytical.AnalyticalTest, analytical.PlateSet, core.AuditEvent
reviewed: 2026-12-15
summary: Record the agar plates, or the tubes of a most probable number, of the next replicate as they go into the incubator: the dilutions, the incubator and its temperature, and the equipment and lots used.
---

## Common tasks
### Record plates going into the incubator
1. On the test record select [[Plates into the incubator]].
2. Select the [[Incubator]], enter its [[Incubator temperature]] and tick any [[Other equipment used]] and [[Reagent and standard lots used]], such as the medium lot.
3. For each dilution plated enter the [[Dilution factor]], the [[Volume on each plate (mL)]] and the number of [[Plates]].
4. Select [[Record plates in the incubator]]. The test record opens and says when the plates can be read.
### Record tubes for a most probable number
1. On the test record select [[Tubes into the incubator]].
2. Select the [[Incubator]], enter its [[Incubator temperature]] and tick the lots used, such as the broth lot.
3. Three dilutions are filled in. Check each [[Dilution factor]], [[Volume in each tube (mL)]] and number of [[Tubes]], and change or add rows to match what you inoculated.
4. Select [[Record tubes in the incubator]]. The test record opens and says when the tubes can be read.
### Plate a product that is not diluted
1. In the first dilution row enter 1 as the [[Dilution factor]] (the product itself) and the volume plated.
2. Clear the other rows, or fill them in for the dilutions you also plated.
## Good to know
- A test counted on plates or tubes takes no typed result. Each replicate is recorded here, then read, and the count is calculated from what was read.
- The reading window opens and closes by the server's clock, counted from the moment you record the plates or tubes, not from the time you enter.
- The incubator temperature must be inside the range the method approves, or nothing is saved.
- Recording the plates or tubes makes you an author of the test's data, so you cannot review it or sign that it cannot be completed.
- Once any plates or tubes were recorded here, the test cannot take a contract laboratory result.

## Purpose

Starts the next replicate of a test whose frozen method counts colonies on plates or, for a most probable number, reads tubes as positive or negative. It records what was plated or inoculated and what is incubated in, checked at the bench like any result, so that the plates or tubes can later be read within the method's incubation window.

## Who can use it

- Sign-in required. **Analyst** role only; others, and an administrator without the analyst role, receive 403 Forbidden.
- Before saving, the system checks again that your account is active and you still have the analyst role.
- The **Plates into the incubator** button (**Tubes into the incubator** when the method's plate count is a most probable number) shows on the test record to analysts when the test accepts them (see Rules). The server repeats every check.
- Opening the page when plates or tubes cannot be recorded redirects to the test record with a warning (see Rules).

## Layout

- **Breadcrumbs**: Testing, the lot or other subject, the test number, "Plates into the incubator" ("Tubes into the incubator"). Title: "Plates of replicate N into the incubator ·" ("Tubes of replicate N into the incubator ·") and the test number.
- **Record card**: Test, lot and sample, Specification, Acceptance, the record revision and the approved procedure as one line. On plates it is labelled **Plate count**: medium; at least N plates at each dilution; the counted clause and the rule in brackets, for example "plates with 15 to 300 colonies are counted (weighted mean of the plates in a counting range)" or "a plate is counted with fewer than 250 colonies (harmonised pharmacopoeial rule)"; incubation temperature range; reading hours after the plates go in. For tubes it is labelled **Most probable number**: medium; at least N tubes at each dilution; "each tube is read as positive or negative (most probable number from tubes at serial dilutions)"; incubation range; reading hours after the tubes go in.
- **Form sections**: "Incubation: <medium>" (Incubator, Incubator temperature, Other equipment used, Reagent and standard lots used), "Dilution 1 (least diluted)", "Dilution 2 (optional)" to "Dilution 6 (optional)", "Note".
- **Buttons**: **Cancel** and **Record plates in the incubator** (**Record tubes in the incubator**).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record plates in the incubator** / **Record tubes in the incubator** | The page opens | Analyst | Stores the plates or tubes as incubating; shows "Plates of replicate N recorded in the incubator. Read them between <from> and <to>." ("Tubes of replicate N ...") and returns to the test record |
| **Cancel** | Always | Analyst | Returns to the test record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Incubator | `PlateSet.incubator` | Choice of the bench's equipment | Yes | Help: "Incubation at <range> °C." The bench checks it like any instrument; its asset number is kept. |
| Incubator temperature | `PlateSet.temperature_in` | Decimal, 1 decimal place, °C | Yes | "As the incubator shows it, in °C." Must be inside the approved range, ends included. |
| Other equipment used | `PlateSet.eligibility` | Checkboxes | When the method requires equipment | "The incubator is recorded already; select any other instrument used." Shown when the bench offers equipment or the method requires it. |
| Reagent and standard lots used | `PlateSet.eligibility` | Checkboxes | When the method requires lots | The medium or broth and any other lots used. Shown when there are lots to choose or the method requires them. |
| Dilution factor | `PlateSet.dilutions` | Number, at least 1 (up to 10^12), up to 6 decimals | Row 1 | "10 for 1 in 10; 1 for the product itself." Six rows; a row left entirely blank is not used. Initial factors 10 and 100 on plates; 10, 100 and 1000 for tubes. |
| Volume on each plate (mL) / Volume in each tube (mL) | `PlateSet.dilutions` | Number, above 0 and at most 1000, up to 4 decimals | Row 1 | Volume of that dilution on each plate or in each tube. Initial value 1 in the prefilled rows (rows 1 and 2 on plates, 1 to 3 for tubes). |
| Plates / Tubes | `PlateSet.dilutions` (`plates`, or `tubes` for a most probable number) | Whole number, from the method's number at each dilution to 10 | Row 1 | Help: "At least N." Initially the method's number in the prefilled rows. |
| Note | `AuditEvent.reason` | Text, max 2000 | No | "Optional, for example the preparation of the first dilution." Audit reason; default "Plates went into the incubator." or "Tubes went into the incubator." |

## Rules and hidden logic

- A missing instrument check prevents use when the approved version requires a pass for the current interval. A failure takes the instrument out of service. After maintenance or a repair, the [equipment record](/laboratory/equipment/) shows whether a later passing check or an independently accepted passing calibration is also required.

- If the test changes while a form for a sample unit is open, entry is refused. Check the next unit on the test and open a fresh form.

- A sample-unit test keeps a separate set for each numbered unit.

- **Redirects with a warning** (opening or submitting): "This test is not accepting observations." (test not Open, or its lot no longer in quarantine or its pull not open for testing); the supplier-result refusal when a supplier result stands in place of the test; "This test is not counted on plates."; the contract laboratory message when a contract laboratory reported the result ("This test holds a result reported by a contract laboratory. ..."); "Add this test to a QC batch before recording results." when the method runs in a batch and none is assigned; "Plates are recorded for every replicate of this test." ("Tubes are recorded for every replicate of this test.") when each replicate has its plates or tubes; the bench hold when no bench is configured.
- **Replicate number**: plate or tube sets recorded so far plus 1, assigned by the server. A replicate whose plates or tubes were set aside or found not countable keeps its number and gives no result.
- **Validations on plates**: "Give the factor, the volume and the plates of this dilution, or none." for a part-filled row; "Select the incubator."; "Each dilution is plated once; two have the same factor."; "The method plates at least N plates at each dilution (at most 10)."; the temperature refusal "The incubator read T °C as the plates went in; the method incubates at <range>."
- **Validations for tubes**: "Give the factor, the volume and the tubes of this dilution, or none."; "Each dilution is inoculated once; two have the same factor."; "The method inoculates at least N tubes at each dilution (at most 10)."; "Inoculate at least two tubes in all: one tube gives no MPN."; "The product in the tubes of one dilution is at most 1000 times that of the next: a wider gap leaves the most probable number between them undecided."; "The incubator read T °C as the tubes went in; the method incubates at <range>." Form errors return status 422 and save nothing.
- **Bench checks**: your qualification for the method, the incubator and every other instrument and lot are checked as for any result. A refusal shows "Refused: <subject>: <reason>" and saves nothing. The evidence is kept with the plates or tubes and reused when they are read.
- **Effect**: in one transaction the set is stored with the server's start time (tubes keep each dilution's factor, volume in each tube and number of tubes), the test revision and the revision of the lot (or pull) rise by 1 and `plates.started` is audited with the dilutions, incubator, temperature and bench evidence.
- Plates and tubes cannot be edited afterwards. They end once: read, found not countable or set aside.

## Related pages

- Test record (return target; shows the Plates or Tubes panel).
- Read the plates or tubes, Set aside the plates or tubes, Correct the colonies or positive tubes.
- Plate count of a method version (where the procedure is approved).
