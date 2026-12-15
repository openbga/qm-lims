---
title: Record observation
urls: analytical:observation_new
views: analytical.views.observation_new
templates: analytical/form.html, analytical/_summary.html
models: worksheets.ReadingOrigin, worksheets.Worksheet, worksheets.Checklist, analytical.AnalyticalTest, analytical.Observation, analytical.InstrumentReading, quality.Lot, quality.Sample, laboratory.Qualification, laboratory.DeviceConnection
reviewed: 2026-12-15
summary: Record the next replicate of an open test, with the equipment and lots used and where the original observation is kept.
---

## Common tasks
### Record a numeric or count reading
1. Enter the reading exactly as read in [[Observed value]], or [[Observed count]] for a count.
2. For a result below the reporting limit, enter the limit and tick [[Reported as less than this value]].
3. Tick the [[Equipment used]] and [[Reagent and standard lots used]], fill in [[Original record]] and select [[Record observation]].
### Record a number from a reviewed worksheet
1. Choose [[Record reading in Testing]] on your reviewed worksheet when offered. Check [[Reviewed worksheet]], [[Checklist]], the test and the unit.
2. Enter [[Observed value]] by hand and give the [[Original record]]. Both start empty. For a less-than value, use the ordinary test form.
3. Select the resources actually used and choose [[Record observation]]. Check the link to the reviewed worksheet on the test.
### Record a qualitative reading
1. For large-unit Test B, check the unit number and [[Recording group]] for the first six units.
2. Choose the outcome under [[Observed result]] and describe it in [[What was observed]].
3. Fill in [[Original record]] and select [[Record observation]].
### Record a calculated result
1. Enter each input the form asks for. The server calculates the value with the approved formula.
2. Fill in [[Original record]] and select [[Record observation]].
### Read a value from a connected balance or meter
1. Under the value, select [[Read from]] and the instrument. The first time, choose the serial port it is on.
2. Check the value and what the device sent, shown under the field. Select [[Type instead]] to type it.
3. Fill in the rest and select [[Record observation]]. The instrument is ticked under [[Equipment used]].
## Good to know
- Every reading is kept on the test as the device sent it, even one you do not record.
- Never enter a nondetect as zero: a less-than result is stored as recorded. A unit judged in stages is a number: a mass for mass variation, an outcome for disintegration, a count for a sampling plan.
- The bench checks your qualification and every resource you select. It keeps a record of a refusal. The refused observation is not saved.
- When the method runs in a QC batch, add the test to a batch first. A test counted on plates or tubes takes no typed result; use Plates or Tubes into the incubator.
- Recording makes you an author of the test's data, so you cannot review it.

## Purpose

Record the next replicate observation of a test, with the location of its original record.

## Who can use it

- Sign-in required. **Analysts** only; others receive 403.
- Before saving, the system checks again that your account is active and you still have the analyst role.
- Only the analyst who opened a linked worksheet can record a reading from it after independent review. Other analysts can still use ordinary Testing under the usual rules.
- A test in the wrong state, one that holds a result reported by a contract laboratory, or one whose requirement a supplier result is proposed or accepted for, redirects you back to the test record with a warning (see Rules).
- **Admin** alone, or a superuser without a lab role, receives 403 when opening the page or posting it; admin is not a scientific role. Admin together with the required role may act, subject to the same independence rules.

## Layout

- From an eligible worksheet, **Record reading in Testing** adds the test number to the heading. Its summary includes **Reviewed worksheet** and **Checklist**. Only a manual number, resource choices and the original record are available. There is no less-than or connected instrument control on this route.
- Heading "Record replicate N · T-n" ("Record unit N · T-n" for a test judged in stages, "Record the count of sample N · T-n" for a count judged by a sampling plan) and breadcrumbs.
- Summary card: Test (number, name and code), Lot and sample (sample under the lot), Specification (code and version, hash under it), Acceptance, Record revision, Unit (numeric and count tests only; for mass variation the unit the masses are weighed in), and for a test judged in stages **Stage** (for example "2 of 3: 6 more units: mean of 12 units ≥ 80 %; no unit < 65 %", or for content uniformity "2 of 2: 20 more units: acceptance value of 30 units ≤ 15.0 (k = 2.0); no unit below 0.75 M or above 1.25 M", or for disintegration "2 of 2: 12 more units: at least 16 of 18 units conform"); for a sampling plan **Sample** (for example "2 of 2: 50 more units: accept with at most 3 nonconforming units in the 100 units inspected, reject with 4 or more") and **Counted** ("Nonconforming units" or "Nonconformities").
- The summary shows **Recording group** for the first six units of large-unit Test B.
- Form, mass variation: **Mass of the unit**, in the unit the masses are weighed in, and **Original record**; no less-than box.
- Form, numeric and count tests: **Observed value** (**Observed count** for counts), **Reported as less than this value**, **Original record**. A count judged by a sampling plan shows **Count found in this sample** and no less-than box.
- Form, qualitative tests: **Observed result** (radio pair), **What was observed**, **Original record**.
- Form, calculated methods: one field per approved input (labelled with its name and unit), **Original record**. No value or less-than field.
- Every form: **Equipment used** and **Reagent and standard lots used** checkboxes before **Original record** (see Fields).
- With the page's script, in Chrome or Edge on a computer over HTTPS, and when an instrument has a data connection: under each value a balance or meter can supply (each input of a calculated method, or the value of a numeric result with a unit), a **Read from ASSET** button (one connected instrument) or a **Read <value> from** menu of the connected instruments. Under it, what was read: "Read from ASSET at hh:mm:ss:", what the device sent with its line endings shown (␍␊), and **Type instead**; or why the reading was refused. In another browser the line reads "Reading from an instrument needs Chrome or Edge on a computer, over HTTPS. Type the value as read."
- Summary adds **Calculation** for calculated methods.
- **Cancel**, **Record observation**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record observation** | Always | Analyst | Adds the observation; "Observation recorded."; returns to the test |
| **Cancel** | Always | Analyst | Returns to the test without saving |
| **Read from ASSET** / **Read <value> from** | Ordinary form only. An instrument has a current data connection, the value can be read and the browser offers the Web Serial API | Analyst | Asks for the instrument's serial port (once per instrument and page), sends the requests of its format and passes the answer to the server, which keeps the reading on the test. The value fills the field, which becomes read-only, and the instrument is ticked under **Equipment used**. Each read keeps a new reading |
| **Type instead** | After a reading | Analyst | Clears the field and the reading it names; the value is then typed. The reading stays on the test, not recorded |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reviewed worksheet, Checklist | `ReadingOrigin.worksheet`, `worksheet_revision`, `Worksheet.checklist` | Number, revision and title | — | Exact preparation record for this observation |
| Worksheet evidence (hidden) | — | Text | From a worksheet | Identifies the worksheet revision and current test evidence shown. A stale, missing or repeated reference stops the save |
| Observed value / Observed count | `Observation.value`, `qualifier`, `value_text` | Decimal, 20 digits, 8 decimals; unit from the specification | Yes (numeric and count tests) | "Exact value as read; at most 8 decimal places." (count: "Whole number of zero or more, exactly as read.") followed by "Never enter a nondetect as zero: enter the reporting limit and choose “Reported as less than this value”." |
| Count found in this sample | `Observation.value`, `value_text` | Whole number; unit count | Yes (sampling plan) | "The nonconforming units found in the units of this sample: a whole number of zero or more and at most the units of the sample." (for nonconformities without the bound). More than the sample's units is refused: "Sample 1 has 80 units: it cannot hold 81 nonconforming units." |
| Mass of the unit | `Observation.value`, `value_text` | Decimal, 20 digits, 8 decimals; mg or g | Yes (mass variation) | "Exact mass as weighed, in mg, greater than zero; at most 8 decimal places. For a capsule, the net mass of its contents; for a liquid, the mass removed from the container." Never less than a value. A mass of zero or less is refused: "The mass of a unit must be greater than zero." |
| Reported as less than this value | `Observation.qualifier` ("<") | Checkbox | No (numeric and count tests) | "For a result below the reporting or detection limit (shown as <10). It is stored as recorded and never converted to zero or to the number." The value is kept as the limit with the "<" qualifier |
| Observed result | `Observation.outcome`, `value_text` | Radio: Conforms / Does not conform, or Absent / Present (the pair approved for the test) | Yes (qualitative tests) | Help text shows the acceptance, e.g. "Acceptance: Absent in 25 g (expected: Absent)." |
| What was observed | `Observation.observed_text` | Text, max 200 | Yes (qualitative tests) | "Describe the observation itself, e.g. what was seen or how the test reacted; the outcome is recorded separately." |
| Inputs (calculated methods) | `Observation.inputs` | Decimal per input, at most 8 decimal places; label "name (unit)" | Yes (calculated methods) | "Exact value as read, in <unit>; at most 8 decimal places." Stored as entered, in input order |
| Calculated value | `Observation.value`, `value_text` | Decimal in the calculation unit | — | Set by the server from the inputs; not entered |
| Equipment used | `Observation.eligibility` (equipment) | Checkboxes from the bench: identifier, name and status | When the method requires equipment | "This method requires at least one instrument." or "Select every instrument used, if any." Hidden when the bench offers none and the method does not require one |
| Reagent and standard lots used | `Observation.eligibility` (reagents) | Checkboxes from the bench | When the method requires a lot | As for equipment, for reagent or standard lots |
| Calculation (summary) | `AnalyticalTest.requirement` method calculation | Text | — | Formula, result unit, decimals and method revision; shown for calculated methods |
| Original record | `Observation.raw_reference` | Text, max 200 | Yes | "Notebook page, instrument file or worksheet holding the original observation." |
| Reading of a value | `InstrumentReading.observation` (hidden `reading_<field>`) | Id of a reading | No | Set by **Read from**; empty for a typed value |
| Test (summary) | `AnalyticalTest.id` (shown as T-n), `AnalyticalTest.requirement` name, `AnalyticalTest.test_code` | Text | — | "T-n · name (code)": the test being recorded |
| Lot and sample (summary) | `Lot.number`, `Sample.reference` | Text | — | "lot / sample" the test belongs to; for a stability test the row reads "Lot and stability pull" with "lot / stability pull <pull>" |
| Specification (summary) | `AnalyticalTest.requirement` (source, acceptance) | Text | — | Frozen approved requirement: "source · acceptance", e.g. "95.0 to 105.0 unit", "at least L unit", "more than L and at most U unit", "less than U unit" or, for a qualitative test, "Absent in 25 g (expected: Absent)"; a line with uncertainty U ends with its rule, e.g. "; guarded acceptance, U = 0.8 % (k = 2): accepted from 95.8 to 104.2 %" or "; non-binary statement, U = 0.8 % (k = 2), guard band w = U = 0.8 %: pass from 95.8 to 104.2 %; conditional pass up to the limits, conditional fail up to 0.8 % beyond them, fail further out" |
| Record revision (summary) | `AnalyticalTest.revision` | Integer | — | Test revision when the page opened; recording raises it by 1 |
| Recording group (summary) | `AnalyticalTest.requirement`, next unit | Text | — | Test B shows "1 of 2" for units 1–3 and "2 of 2" for units 4–6. Both groups belong to stage 1. |
| Expected revision (hidden) | `AnalyticalTest.revision` | Integer | Yes for Test B | The revision displayed when the form opened, checked again when recording each unit. |
| Unit (summary) | `AnalyticalTest.requirement` unit | Text | — | Unit the value is stored in (`Observation.unit`); not editable; not shown for qualitative tests, which have no unit |
| Replicate number (title) | `Observation.replicate` | Integer | — | "Record replicate N": current observations + 1, assigned by the server |

## Rules and hidden logic

- A missing instrument check prevents use when the approved version requires a pass for the current interval. A failure takes the instrument out of service. After maintenance or a repair, the [equipment record](/laboratory/equipment/) shows whether a later passing check or an independently accepted passing calibration is also required.

- A sample-unit entry is tied to the test revision shown. If another entry changes the next unit, reopen the test and check the number before entering the result.

- On a sample-unit test the heading identifies the next numbered unit. Enter the individual result. A value at m meets m. A value above m up to and including M counts toward c.

- A change to the lot receipt can hold a count judged by a sampling plan until quality reconciles the inspection basis. Check the lot's requirements and sampling page. A changed population or source after testing starts cannot use the former plan.

- **Manual reading from a worksheet.** The checklist must allow it and both the approval and independent worksheet review must still match the signed records. The test must be the same open, original, in-house lot test with one direct numeric replicate and no observations. The option excludes stages, decision rules, calculations, file imports and methods that require equipment or stock. It is for non-biological manufacturing work identified by the site.
- The steps must have used no equipment or stock. The approved method, checklist, assigned requirement, test evidence and lot revision must still match the reviewed record. Required batch checks must have passed and remain unchanged. A test carried over from an earlier assignment still uses the ordinary test form even when its requirements are equivalent. The server checks these conditions again at save. A mismatched worksheet and test address returns 404.
- Testing writes the ordinary observation and a permanent link to the reviewed worksheet revision together. The audit includes `observation.recorded` and `worksheet.reading_recorded`. Corrections leave the link on the first observation. Signing the worksheet never submits or approves a result.
- **Wrong state** (opening or submitting): redirects to the test record with a warning: "This test is not accepting observations." (test not Open, or lot not in quarantine, or for a stability test its pull not open for testing); "A supplier's result is proposed or accepted in place of this test (SRA-1). Withdraw it on the lot record before testing the requirement in the laboratory." (a supplier result stands in place of the test); "This test holds a result reported by a contract laboratory. It takes no observation made in this laboratory; correct the contract laboratory result instead."; "Add this test to a QC batch before recording results."; "All replicates are recorded. Correct a value instead." (for a test judged in stages, once the units of all its stages are recorded: "Every unit of the acceptance table's stages is recorded. Correct a value instead."; for a disintegration test decided at stage 1 by 3 of its first 6 units: "The acceptance table decided this test at stage 1: no later stage can be met. Submit the result; correct a value only if it was recorded wrongly."; for a sampling plan whose first sample accepts or rejects: "Sample 1 of the sampling plan accepts: no further sample is inspected. Submit the result; correct a count only if it was recorded wrongly." ("rejects" when it rejects), and once every sample of the plan is recorded: "Every sample of the sampling plan is recorded. Correct a count instead."); for mass variation, once the 10 units of stage 1 are recorded while no assay result A counts: "The 10 units of stage 1 are recorded. Whether more are weighed depends on their acceptance value, which needs the assay result A of <assay line>: record further units once it counts."
- **Preconditions**: test Open ("This test is not accepting observations."); lot in quarantine ("Lot ... is no longer in quarantine."), or for a test of a stability pull the pull pulled and not yet accepted and its study active ("Record the pull before testing it.", "This pull is accepted; its tests take no more work.", "Study … is closed; its pulls take no more testing."; once a study is closed its pulls' tests take no more work); no supplier result proposed or accepted in place of the test (the message above; testing and acceptance exclude each other, and the record is withdrawn from its acceptance record first); no result reported by a contract laboratory on the test (the message above; a test is tested here or reported by a contract laboratory, never both); a QC batch assigned when the method needs one ("Assign this test to a QC batch before recording results."); fewer current values than replicates ("All replicates are recorded. Correct a value instead."), or for a test judged in stages fewer than the units of all its stages (a unit after a met stage starts the next stage; see Test record); a unit of a test judged in stages cannot be less than a value ("A unit of a test judged in stages is a number; it cannot be reported as less than a value.").
- **Bench checks**: without a configured bench the page redirects to the test record with "No bench check is configured; results are held." and the server refuses the entry with the same message. After the record locks and validations the bench checks your current qualification for the test's method and every instrument and lot you selected. A refusal shows each reason, as "Refused: <subject>: <reason>", on the checkbox list of the refused instrument or lot, or above the form for your qualification (for example "Refused: analyst.test: No approved, current qualification for “<method>”."). Nothing is saved; the refused attempt is audited by the bench. The accepted evidence (user, activity, qualification, equipment and lots with their use records) is frozen on the observation and in its audit event.
- **Required resources**: a method that requires equipment refuses an entry with none selected ("Select the instrument used; this method requires one."); the same applies to reagent or standard lots. The server repeats this check ("Method <code> requires at least one instrument; select the equipment used.").
- **Suitable resources**: the lines come from the approved content of the method version the test is frozen to. Where it lists instrument categories, every instrument selected must be of a listed category; a lot of a kind it lists (reagent, reference standard or prepared solution), or prepared from a lot of such a kind, must be a listed one or prepared from one, while lots of other kinds stay open; every required line must be answered, and such a line makes the matching field required on the form; an instrument whose line asks for it needs an approved, current qualification whose activity is the method code. These refusals appear with the calibration, service, release, expiry and standardization refusals (a volumetric solution with no standardization recorded), nothing is saved, and the refusal is audited (`resource.use_blocked`).
- **Calculated results**: when the method has a calculation, the form asks for each input instead of the value. The server calculates the value with the approved formula and rounds it half-up to the approved decimals. A missing, non-finite or over-precise input (more than 8 decimal places or 20 digits), a division by zero ("The value cannot be calculated: The formula divides by zero for these values.") or a result too large to store refuses the entry; nothing is saved. A calculated result cannot be reported as less than a value. The inputs as entered and the calculation applied (method, revision, formula, unit, decimals) are stored on the observation and in its audit event.
- **Large-unit Test B.** The group follows the unit number and gives no information about the physical run. If the test changes before you save, the form refuses the observation. On "Record changed. Reload and review before continuing." reopen the test and check the next unit.
- **Form by result type** (from the frozen requirement): numeric and count tests show the value and the less-than checkbox; qualitative tests show the outcome radio pair and **What was observed**, with no numeric field.
- **Reading validation** (form errors, status 422, nothing saved): "A count must be a whole number of zero or more."; "A less-than result needs a value greater than zero."; "A qualitative result cannot be reported as less than a value."; "Choose the observed result: Absent or Present." (or Conforms or Does not conform); "Describe what was observed; the outcome alone is not a complete record."
- **As recorded**: the result text is stored exactly as entered ("99.80", "<10") or as the outcome label ("Absent"). A less-than result is never treated as zero or as its number.
- **Readings from instruments**: a reading is taken through the instrument's current data connection. The server reads what the device sent with the connection's format and refuses, storing nothing: a weight the balance did not report as stable, an overload or underload, an error answer, a value that is not a plain number or has more than 8 decimals, anything besides the expected answer (set the instrument to answer requests only), a serial number other than the connection's ("The device reported serial number … names …"), and a unit other than the value's ("ASSET reported its reading in g; this value is in mg. Set the instrument to mg, or type the value."). An accepted reading is kept at once with the server's time, the connection and what the device sent, and `instrument.read` is audited on the test; the test's revision and its lot's (or pull's) rise by 1. The Orion Star format does not say whether the reading was stable: read once the meter shows a stable reading.
- **Recording a reading**: when you record, each reading named is checked under the record's locks. Refusals, on the field, store nothing: "This reading was not taken for this value of this test."; "A reading is recorded by the person who took it."; "This reading is already recorded in a replicate. Read again."; "This value was read from ASSET; select ASSET under Equipment used."; "The data connection of ASSET changed after this reading. Read again."; "The value differs from the reading … taken from ASSET. Read again, or clear the reading and type the value." After any of these but the equipment refusal, the form shows again with that value and its reading emptied: read it again or type it. The value recorded is the device's number as it wrote it. `observation.recorded` lists the readings recorded.
- **Blank record**: "Record where the original observation is kept." when the original record is only spaces.
- **Effect**: in one transaction the observation is stored with the next replicate number, the test revision and the revision of the lot (or, for a stability test, of the pull) rise by 1, and `observation.recorded` is audited with your identity, the reading as recorded (value text, qualifier, outcome, what was observed, inputs and calculation) and the bench evidence. The server sets time and recorder.
- **Tests counted on plates or tubes**: when the frozen method has a plate count, opening the page redirects to the test record with the warning "This result is counted on plates: record the plates as they go into the incubator, then read them. Correct a count by correcting the plates' colonies." or, for a most probable number, "This result is a most probable number: record the tubes as they go into the incubator, then read them. Correct a count by correcting the positive tubes."; a submission that reaches the server anyway is refused with the same message and nothing is saved. The test record does not offer **Record observation** for such a test; it offers **Plates into the incubator** or **Tubes into the incubator**.
- **Validation errors** show on the form with status 422; nothing is saved.
- Out-of-limit values are recorded as entered and marked "No" under Within limits ("Cannot be shown" for a less-than result that cannot be shown to conform; "No" under As expected for a deviating qualitative outcome).

## Related pages

- Test record (return target).
- [Worksheets](/worksheets/) and the reviewed worksheet.
- Record contract laboratory result (for a result an outside laboratory reported).
- [Testing: tests](/testing/)
