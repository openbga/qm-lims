---
title: Correct observation
urls: analytical:observation_correct
views: analytical.views.observation_correct
templates: analytical/form.html, analytical/_summary.html
models: analytical.Observation, analytical.AnalyticalTest, analytical.InstrumentReading, quality.Lot, quality.Sample, laboratory.Qualification, laboratory.DeviceConnection
reviewed: 2026-12-15
summary: Correct one replicate of an open test by adding a linked correction with your reason. The original result stays visible in the record.
---

## Common tasks
### Correct a replicate
1. Enter the corrected reading as on Record observation, for example in [[Observed value]] or [[Observed result]]. A value can also be read again from a connected balance or meter.
2. Check [[Original record]] and tick the equipment and lots used. For the first six units of large-unit Test B, check [[Recording group]] against the unit number.
3. Enter the [[Reason for correction]] and select [[Correct observation]].
### Correct a submitted result
1. Ask a reviewer to return the test from the test record first. Only an open test can be corrected.
## Good to know
- The earlier value stays in the record, struck through and marked superseded. The new row is marked correction.
- Any analyst may correct a replicate. The original recorder and you both count as authors, so neither can review the test.
- A replicate reported by a contract laboratory is corrected only with the whole contract laboratory result.
- An out-of-specification result cannot be returned, so it cannot be corrected here. The investigation decides.
- To change a value again, correct the newest row: a row that was already corrected cannot be corrected.

## Purpose

Correct one replicate result by adding a linked correction. The original result stays visible in the record. A correction may change the value, the less-than qualifier or the qualitative outcome.

## Who can use it

- Sign-in required. **Analysts** only; others receive 403.
- Before saving, the system checks again that your account is active and you still have the analyst role.
- Not restricted to the original recorder. Not enforced by this page: any rule about who may correct whose entry.
- **Admin** alone, or a superuser without a lab role, receives 403 when opening the page or posting it; admin is not a scientific role. Admin together with the required role may act, subject to the same independence rules.

## Layout

- Heading "Correct replicate N · T-n" ("Correct the count of sample N · T-n" for a count judged by a sampling plan).
- Summary card: test facts, **Recording group** for the first six units of large-unit Test B, "Result being corrected", "What was observed" (when recorded) and "Original record".
- Form, numeric and count tests: **Observed value** (**Observed count** for counts), **Reported as less than this value**, **Original record** (prefilled), **Reason for correction**. A count judged by a sampling plan shows **Count found in this sample** and no less-than box.
- Form, qualitative tests: **Observed result** (radio pair), **What was observed** (the correction carries its own), **Original record** (prefilled), **Reason for correction**.
- Form, calculated methods: every input again (labelled with its name and unit), **Original record**, **Reason for correction**. Summary adds "Inputs being corrected" and **Calculation**.
- Every form: **Equipment used** and **Reagent and standard lots used** checkboxes before **Original record**.
- **Cancel**, **Correct observation**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Correct observation** | Always | Analyst | Adds a correction; "Correction recorded; the original value is preserved."; returns to the test |
| **Cancel** | Always | Analyst | Returns to the test |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Observed value / Observed count | `Observation.value`, `qualifier`, `value_text` | Decimal, 20 digits, 8 decimals; unit from the specification | Yes (numeric and count tests) | "Exact value as read; at most 8 decimal places." (count: "Whole number of zero or more, exactly as read.") followed by "Never enter a nondetect as zero: enter the reporting limit and choose “Reported as less than this value”." |
| Reported as less than this value | `Observation.qualifier` ("<") | Checkbox | No (numeric and count tests) | "For a result below the reporting or detection limit (shown as <10). It is stored as recorded and never converted to zero or to the number." The value is kept as the limit with the "<" qualifier |
| Count found in this sample | `Observation.value`, `value_text` | Whole number; unit count | Yes (sampling plan) | As on Record observation: the nonconforming units (at most the units of the sample: "Sample 1 has 50 units: it cannot hold 51 nonconforming units.") or the nonconformities found in the sample. The plan then decides again on the counts as corrected. |
| Observed result | `Observation.outcome`, `value_text` | Radio: Conforms / Does not conform, or Absent / Present (the pair approved for the test) | Yes (qualitative tests) | Help text shows the acceptance, e.g. "Acceptance: Absent in 25 g (expected: Absent)." |
| What was observed | `Observation.observed_text` | Text, max 200 | Yes (qualitative tests) | "Describe the observation itself, e.g. what was seen or how the test reacted; the outcome is recorded separately." |
| Inputs (calculated methods) | `Observation.inputs` | Decimal per input, at most 8 decimal places; label "name (unit)" | Yes (calculated methods) | "Exact value as read, in <unit>; at most 8 decimal places." Stored as entered, in input order |
| Calculated value | `Observation.value`, `value_text` | Decimal in the calculation unit | — | Set by the server from the inputs; not entered |
| Equipment used | `Observation.eligibility` (equipment) | Checkboxes from the bench: identifier, name and status | When the method requires equipment | "This method requires at least one instrument." or "Select every instrument used, if any." Hidden when the bench offers none and the method does not require one |
| Reagent and standard lots used | `Observation.eligibility` (reagents) | Checkboxes from the bench | When the method requires a lot | As for equipment, for reagent or standard lots |
| Calculation (summary) | `AnalyticalTest.requirement` method calculation | Text | — | Formula, result unit, decimals and method revision; shown for calculated methods |
| Inputs being corrected (summary) | `Observation.inputs` | Text | — | Inputs of the result being corrected, e.g. "Sample absorbance 0.500 AU" |
| Original record | `Observation.raw_reference` | Text, max 200 | Yes | Source of the corrected value |
| Reason for correction | `Observation.reason` | Text, max 2000 | Yes | "The original result stays visible in the record." |
| Test (summary) | `AnalyticalTest.id` (shown as T-n), `AnalyticalTest.requirement` name, `AnalyticalTest.test_code` | Text | — | "T-n · name (code)": the test being recorded |
| Lot and sample (summary) | `Lot.number`, `Sample.reference` | Text | — | "lot / sample" the test belongs to; for a stability test "Lot and stability pull" |
| Specification (summary) | `AnalyticalTest.requirement` (source, acceptance) | Text | — | Frozen approved requirement: "source · acceptance", e.g. "95.0 to 105.0 unit", "at least L unit", "more than L and at most U unit", "less than U unit" or, for a qualitative test, "Absent in 25 g (expected: Absent)" |
| Record revision (summary) | `AnalyticalTest.revision` | Integer | — | Test revision when the page opened; recording raises it by 1 |
| Recording group (summary) | `Observation.replicate` | Text | — | Large-unit Test B shows "1 of 2" for units 1–3 and "2 of 2" for units 4–6. A correction stays in that group and the table judges the current observations again. |
| Result being corrected (summary) | `Observation.value_text`, `Observation.unit` | Text as recorded + unit (no unit for qualitative tests) | — | The current result this correction supersedes, e.g. "<10 CFU/g" or "Absent"; it stays visible struck through |
| What was observed (summary) | `Observation.observed_text` | Text | — | Shown when the result being corrected recorded an observation |
| Original record (summary) | `Observation.raw_reference` | Text | — | Original record of the value being corrected; prefilled into the input |
| Replicate number (title) | `Observation.replicate` | Integer | — | "Correct replicate N": the correction keeps this replicate number |

## Rules and hidden logic

- A missing instrument check prevents use when the approved version requires a pass for the current interval. A failure takes the instrument out of service. After maintenance or a repair, the [equipment record](/laboratory/equipment/) shows whether a later passing check or an independently accepted passing calibration is also required.

- For a sample-unit plan, correct the numbered unit that was wrong. The original stays visible. Submission judges the set with the corrected reading.

- **Wrong state**: opening or submitting this page when the record is not in the right state redirects to the test record with the warning "Only current observations of open tests can be corrected.". A replicate reported by a contract laboratory is refused the same way: "This replicate was reported by a contract laboratory. Correct the contract laboratory result as a whole."
- **Preconditions**: test must be Open ("Only open tests can be corrected. A reviewer must return a submitted test first."); lot in quarantine (or, for a stability test, the pull pulled and not yet accepted and its study active; once the study is closed its pulls' tests take no more work); the observation must not already be corrected ("This observation has already been corrected."); it was made in this laboratory, not reported by a contract laboratory (the message above; the server repeats the check).
- **Bench checks**: without a configured bench the page redirects to the test record with "No bench check is configured; results are held." and the server refuses the entry with the same message. After the record locks and validations the bench checks your current qualification for the test's method and every instrument and lot you selected. A refusal shows each reason, as "Refused: <subject>: <reason>", on the checkbox list of the refused instrument or lot, or above the form for your qualification (for example "Refused: analyst.test: No approved, current qualification for “<method>”."). Nothing is saved; the refused attempt is audited by the bench. The accepted evidence (user, activity, qualification, equipment and lots with their use records) is frozen on the observation and in its audit event.
- **Required resources**: a method that requires equipment refuses an entry with none selected ("Select the instrument used; this method requires one."); the same applies to reagent or standard lots. The server repeats this check ("Method <code> requires at least one instrument; select the equipment used.").
- **Suitable resources**: the lines come from the approved content of the method version the test is frozen to. Where it lists instrument categories, every instrument selected must be of a listed category; a lot of a kind it lists (reagent, reference standard or prepared solution), or prepared from a lot of such a kind, must be a listed one or prepared from one, while lots of other kinds stay open; every required line must be answered, and such a line makes the matching field required on the form; an instrument whose line asks for it needs an approved, current qualification whose activity is the method code. These refusals appear with the calibration, service, release, expiry and standardization refusals (a volumetric solution with no standardization recorded), nothing is saved, and the refusal is audited (`resource.use_blocked`).
- **Calculated results**: when the method has a calculation, the form asks for each input instead of the value. The server calculates the value with the approved formula and rounds it half-up to the approved decimals. A missing, non-finite or over-precise input (more than 8 decimal places or 20 digits), a division by zero ("The value cannot be calculated: The formula divides by zero for these values.") or a result too large to store refuses the entry; nothing is saved. A calculated result cannot be reported as less than a value. The inputs as entered and the calculation applied (method, revision, formula, unit, decimals) are stored on the observation and in its audit event.
- **Replicates counted on plates or tubes**: the test record shows **Correct colonies**, or **Correct positive tubes** for a most probable number (see Correct the colonies or positive tubes), instead of **Correct** for them. Opening this page for a replicate of such a test redirects to the test record with the warning "This result is counted on plates: record the plates as they go into the incubator, then read them. Correct a count by correcting the plates' colonies." or "This result is a most probable number: record the tubes as they go into the incubator, then read them. Correct a count by correcting the positive tubes."; the server refuses a submission with the same message.
- **Correction of a calculated result** re-enters every input; the original row keeps its own inputs and calculation. The bench checks the correcting analyst, not the original author.
- **Form by result type** (from the frozen requirement): numeric and count tests show the value and the less-than checkbox; qualitative tests show the outcome radio pair and **What was observed**, with no numeric field.
- **Reading validation** (form errors, status 422, nothing saved): "A count must be a whole number of zero or more."; "A less-than result needs a value greater than zero."; "A qualitative result cannot be reported as less than a value."; "Choose the observed result: Absent or Present." (or Conforms or Does not conform); "Describe what was observed; the outcome alone is not a complete record."
- **As recorded**: the result text is stored exactly as entered ("99.80", "<10") or as the outcome label ("Absent"). A less-than result is never treated as zero or as its number.
- **Readings from instruments**: as on Record observation, a value of the correction can be read from an instrument with a current data connection (**Read from ASSET**, **Type instead**); the same checks apply when you record, and `observation.corrected` lists the readings the correction records. The readings of the corrected row stay with it.
- **Effect**: a new row with the same replicate number supersedes the old one; the test revision and the revision of the lot (or, for a stability test, the pull) rise by 1; `observation.corrected` is audited with the before and after readings as recorded (value text, qualifier, outcome, what was observed, inputs and calculation), the bench evidence and your reason.
- **Display**: the old value is struck through and marked "superseded"; the new row is marked "correction".
- If the first observation came from a reviewed worksheet, the original row keeps the worksheet number and revision. The correction has its own author, evidence and reason in Testing.
- **Independence**: a corrected original still counts as that user's data, so a superseded author cannot review the test.
- Out-of-specification submitted tests cannot be returned, so they cannot be corrected.
- **Count with an isolate**: a correction that leaves a count in CFU with no replicate showing colonies is refused when an isolate was picked from it ("LI-n was picked from this count: it keeps a replicate that shows colonies. A count corrected to no growth would leave the isolate without the colonies it came from."); nothing is saved.

## Related pages

- Test record (return target).
- Record contract laboratory result (corrects a reported result as a whole).
