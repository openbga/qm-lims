---
title: Record contract laboratory result
urls: analytical:contract_result
views: analytical.views.contract_result
templates: analytical/form.html, analytical/_summary.html
models: analytical.AnalyticalTest, analytical.Observation, quality.Lot, quality.Sample, laboratory.ContractLaboratory, laboratory.ContractApproval, laboratory.ContractUse
reviewed: 2026-12-15
summary: Record what a contract laboratory's report states for a test, every replicate (or every unit of each stage it reached) at once, or correct it as a whole. The laboratory needs an approval covering the report date.
---

## Common tasks
### Record a contract laboratory result
1. Choose the [[Contract laboratory]], then enter the [[Report number]] and [[Date of the report]].
2. Enter [[Where the report is kept]] and each replicate's result as the report states it.
3. Select [[Record contract laboratory result]].
### Record a report of a test judged in stages
1. Enter the report details as for any result.
2. Enter every unit of stage 1, then the units of each later stage the report reached. Leave the stages it did not reach blank.
3. Select [[Record contract laboratory result]]. The acceptance table judges the units at once.
### Record mass variation
1. Check that the report used the test shown under [[Reviewed assay result A]]. Enter [[Assay result A on the report]] as printed.
2. Enter each mass in the unit shown, starting at [[Mass of unit 1]]. For capsules, use the mass of the contents.
3. Enter all 10 masses or, if the report went on to stage 2, all 30. Select [[Record contract laboratory result]].
### Correct a recorded result
1. On the test record, select [[Correct contract laboratory result]]. Check the recorded values against the report. Enter A again if another assay now counts.
2. Change what was wrong, enter the [[Reason for correction]] and select [[Correct contract laboratory result]].
## Good to know
- A test is tested here or reported by a contract laboratory, never both. It then takes no observation and cannot join a QC batch.
- Use the units on the form. Never convert a result in another unit or enter a nondetect as zero. The laboratory keeps its method calculations.
- A report must reach a stage that decides the test. For mass variation, the assay on the report must match the reviewed assay for the same material exactly.
- Recording or correcting the result makes you an author, so you cannot review the test.
- A correction keeps every unit. Adding units or changing the laboratory, report or assay requires another approval check.

## Purpose

Records what an outside contract laboratory's report states for a test, as the test's own result, every replicate at once. For a test judged in stages (dissolution, content uniformity, mass variation, disintegration or a sampling plan) it records every unit of each stage the report reached, or the count of each sample it inspected. When the test already holds a contract laboratory result, the same page corrects that result as a whole.

## Who can use it

- Sign-in required. **Analysts** only; others receive 403. The test record shows **Record contract laboratory result** or **Correct contract laboratory result** only to analysts.
- Before saving, the system checks again that your account is active and you still have the analyst role.
- You need no qualification for the method. The page checks the laboratory's approval. You do not select equipment or lots.
- A test that cannot take a report redirects you to the test record with a warning (see Rules).
- **Admin** alone, or a superuser without a lab role, receives 403 when opening the page or posting it; admin is not a scientific role. Admin together with the required role may act, subject to the same independence rules.

## Layout

- Heading "Record contract laboratory result · T-n" ("Correct contract laboratory result · T-n" for a correction) and breadcrumbs.
- Summary card: Test (number, name and code), Lot and sample (sample under the lot), Specification (code and version, hash under it), Acceptance, Record revision, Method, Replicates (for a test judged in stages **What the report states**), **Reviewed assay result A** for mass variation and **What is checked**. A correction adds Result being corrected, Reported by and Report kept at, and one more sentence under What is checked.
- Note: "Fields marked * are required. The server records the time and your identity."
- Form: **Contract laboratory**, **Report number**, **Date of the report**, **Where the report is kept**, then the result fields of every replicate. A correction ends with **Reason for correction**.
- Result fields, numeric and count tests: **Reported value (unit)** and **Reported as less than this value**. Qualitative tests: **Reported result** (radio pair) and **Wording on the report**. With more than one replicate each label starts with the replicate, for example "Replicate 2 reported value (%)".
- Test judged in stages: the form is in sections: **Report** (the four report fields and, for mass variation, **Assay result A on the report**), then one section per stage, "Stage 1: units 1 to 6", "Stage 2: units 7 to 12, when the report reached it" and so on (a sampling plan: "Sample 1: 50 units", "Sample 2: 50 units, when the report inspected it"), and **Correction** for the reason. Each unit is **Unit N** (numeric, with the unit as an addon, no less-than box), **Mass of unit N** (mass variation), **Count found in sample N** (a plan), or **Unit N: reported result** and **Unit N: wording on the report** (disintegration).
- **Cancel**, **Record contract laboratory result** (or **Correct contract laboratory result**).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record contract laboratory result** | The test holds no result | Analyst | Adds one observation per replicate (per unit or sample of a test judged in stages); "Contract laboratory result recorded."; returns to the test |
| **Correct contract laboratory result** | The test holds a contract laboratory result | Analyst | Adds a linked correction of every replicate, and for a test judged in stages a new observation for each unit of a later stage it adds; "Contract laboratory result corrected; the result recorded before is kept."; returns to the test |
| **Cancel** | Always | Analyst | Returns to the test without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Contract laboratory | `Observation.eligibility` (contract: laboratory and approval), `ContractUse.approval` | Menu, starts at "Select the laboratory" | Yes | "Laboratories with a signed approval for this method. The approval must cover the date of the report." Each choice reads "code · name · approved from to until", with every signed period, also one that has run out. In a correction the laboratory already recorded stays in the menu when it holds no signed, unrevoked approval any more, as "code · name · as recorded" |
| Report number | `Observation.eligibility` (contract: report), `ContractUse.report_number` | Text, max 120 | Yes | "As printed on the laboratory's report or certificate of analysis." |
| Date of the report | `Observation.eligibility` (contract: report), `ContractUse.report_date` | Date | Yes | "As printed. It cannot be in the future." The approval must cover this date |
| Where the report is kept | `Observation.raw_reference` | Text, max 200 | Yes | "Document number or location in your controlled records." Shown as Original record on the test |
| Reported value (unit) | `Observation.value`, `qualifier`, `value_text` | Decimal, 20 digits, 8 decimals; unit from the specification | Yes (numeric and count tests) | "As the report states it; at most 8 decimal places." (count: "Whole number of zero or more, as the report states it.") followed by "Do not convert a result stated in another unit, and never enter a nondetect as zero." |
| Reported as less than this value | `Observation.qualifier` ("<") | Checkbox | No (numeric and count tests) | "For a result printed as <10. It is kept as reported and never becomes zero or the number." |
| Reported result | `Observation.outcome`, `value_text` | Radio: Conforms / Does not conform, or Absent / Present (the pair approved for the test) | Yes (qualitative tests) | Help text shows the acceptance, e.g. "Acceptance: Absent in 25 g (expected: Absent)." |
| Wording on the report | `Observation.observed_text` | Text, max 200 | Yes (qualitative tests) | "The result in the report's own words, e.g. Complies." |
| Unit N (stages) | `Observation.value`, `value_text` | Decimal, 8 decimals; unit from the specification | Units of stage 1 (and, in a correction, every unit recorded); later stages only when the report reached them | Unit 1 helps: "As the report states it; at most 8 decimal places. Do not convert a result stated in another unit." No less-than result |
| Assay result A on the report | `Observation.eligibility` (contract, assay) | Decimal, 20 digits, up to 8 decimal places, in the assay unit | Yes for mass variation | Check that the report used the reviewed assay shown above. Enter A exactly as reported, without rounding or converting units. |
| Mass of unit N | `Observation.value`, `value_text`, `unit` | Positive decimal, at most 8 decimal places, mg or g as shown | As Unit N for mass variation | Enter each mass as printed. Use the final mass on the report even if the method calculates it from other readings. |
| Count found in sample N (sampling plan) | `Observation.value`, `value_text` | Whole number | Sample 1 (and every sample recorded, in a correction) | "The nonconforming units the report found in the 50 units of this sample: a whole number of zero or more." (or the nonconformities) |
| Unit N: reported result / Unit N: wording on the report (disintegration) | `Observation.outcome`, `observed_text` | Radio pair (units of a later stage add **Not reported**, chosen at first); text, max 200 | As Unit N | Unit 1 helps: "The unit's result in the report's own words, e.g. Disintegrated in 7 minutes." |
| Reason for correction | `Observation.reason` | Text, max 2000 | Yes (correction only) | "The result recorded before stays visible in the record." |
| Reviewed assay result A (summary) / Expected assay ID (hidden) | `AnalyticalTest` | Test, code, value and unit / test ID | Yes for mass variation | Identifies the reviewed result used to judge the masses. The server checks the test ID again when the form is submitted. |
| Expected revision (hidden) | `AnalyticalTest.revision` | Integer | Yes | Test revision when the page opened |
| Test / Lot and sample / Specification / Record revision (summary) | `AnalyticalTest`, `Lot.number`, `Sample.reference` | Text | — | As on Record observation ("Lot and stability pull" for a stability test) |
| Method (summary) | `AnalyticalTest.requirement` method | Text | — | "code revision N": the method the approval must name |
| Replicates (summary) | `AnalyticalTest.requirement` replicates | Text | — | "N: the report must state each of them" ("it" for one) |
| What the report states (summary, judged in stages) | `AnalyticalTest.requirement` stages | Text | — | For example "Every unit of each stage the report reached, 6, 12 or 24 units in all: the units of a further stage only where the stage before is not met." (with ", or where another time point tested on the same units needs them." for a time point of a dissolution test whose other time points are tested on the same units). A plan: "The count found in each sample the report inspected, 1 or 2 samples: …". A correction adds "The correction states the 12 units recorded and may add more." ("… recorded." once every unit of the last stage is recorded) |
| What is checked (summary) | — | Text | — | "The laboratory needs a signed approval for this method that covers the date of its report. Its batch QC, instruments, reagents and any calculation inputs stay in its own report, which the reviewer checks." A correction explains when it keeps the approval. For mass variation the laboratory, report and assay must stay the same and no units can be added. |
| Result being corrected / Reported by / Report kept at (summary) | `Observation.value_text`, `eligibility`, `raw_reference` | Text | — | Correction only: the current replicates as recorded, "code · name · report number dated date", and where that report is kept. Mass variation also shows the previous A and assay test. If the assay changed, the form leaves A blank for a fresh check |

## Rules and hidden logic

- A sample-unit report requires all numbered results. A negative count or most probable number is refused. If a report would exceed the server’s field limit, this form is unavailable. In-house work can still be entered one unit at a time.

- For an eligible sample-unit test, the report must state each of the n individual results. Enter them in unit order. A single summary result cannot replace them.

- A change to the lot receipt can hold a count judged by a sampling plan until quality reconciles the inspection basis. Check the lot's requirements and sampling page. A changed population or source after testing starts cannot use the former plan.

- **Wrong state** (opening or submitting): you are redirected to the test record with the first applicable warning: "Lot LOT-TEST-001 is no longer in quarantine." (for a stability test the pull must be pulled and not yet accepted and its study active, else the pull's reason, for example "Study … is closed; its pulls take no more testing."); "This test is not accepting results." (test not Open); "This test is in a QC batch of this laboratory. It is tested here; a contract laboratory's result cannot be recorded on it."; "This test holds observations made in this laboratory. A test is tested here or reported by a contract laboratory, never both."; "Mass variation is judged here from each unit's mass and the reviewed assay result A. A contract laboratory report needs one reviewed, conforming assay result that counts for the same material."; "A supplier's result is proposed or accepted in place of this test (SRA-1). Withdraw it on the lot record before testing the requirement in the laboratory."; "No bench check is configured; results are held."; "No contract laboratory is approved for method METHOD. Quality records and signs the approval under Laboratory, Contract laboratories." (first entry only: a correction always offers the laboratory already recorded).
- **Supplier result in place of the test**: while a result stated on the supplier's certificate is proposed or accepted for this requirement of the lot and not withdrawn, the test takes no contract laboratory result. The page refuses on opening and the server refuses on submission. Withdraw that record from its acceptance record (reached from the lot record) first.
- **Tested here or reported, never both**: a test holding a contract laboratory result takes no observation made here, no correction of a single replicate, and cannot join a QC batch.
- **Approval**: a first entry, and a correction that adds units or names another laboratory, report or assay, is accepted only when the laboratory holds an approval for the test's method code (upper and lower case ignored, any version of the method) that is signed, not revoked, and whose dates include the date of the report, both days inclusive. An approval that has since run out still covers a report dated within it. A revoked approval covers nothing. When several cover the date, the one recorded last is relied on.
- **Refusal by the approval** is shown beside Contract laboratory as "Refused: cl-syn-001: reason". Reasons: "The laboratory is not approved for method “METHOD”."; "No approval for method “METHOD” covers a report dated 2026-01-05."; "The approval for method “METHOD” that covers 2026-01-05 is still awaiting its signature."; "The approval for method “METHOD” that covered 2026-01-05 was revoked; a revoked approval is relied on no further."
- **Refused report**: nothing is stored. A refusal by the approval is audited as `contract.report_refused` on your account, with the test, the method, the laboratory, the report number and date and the reasons. Other errors on this page are not audited.
- **Report details**: "The report cannot be dated in the future." (today in the deployment time zone) appears beside the date. The server repeats the required checks: "Enter the number of the laboratory's report.", "The report number has at most 120 characters.", "Record where the laboratory's report is kept.", "Enter the date of the report.", "Replicate 1: Enter the value the report states.", "Replicate 1: Enter the wording of the result on the report."
- **As reported**: each value is stored as entered ("99.80", "<10") or as the outcome label ("Absent"). The laboratory keeps the inputs to its method calculations. The acceptance table still applies to the values it reported.
- **Specification still applies**: the report must state every replicate the frozen requirement asks for. Its rounding and limits decide the reportable result and conformance at submission, and an out-of-specification result opens an investigation as for any test.
- **Large-unit disintegration (Test B, PDG Q-02 Rev 2).** The two groups shown in **Acceptance** share a six-unit first stage. Enter all six reported results in order. The form takes the whole report together.
- **Judged in stages**: the report states every unit of each stage it reached, all at once, and the acceptance table judges them as units recorded here. The count must be one the table has ("Enter every unit of each stage the report reached: 6, 12 or 24 units."; a plan: "Enter the count of each sample the report inspected: 1 or 2 samples."). A unit left blank before a filled one is refused on its row ("Enter unit 9, or leave every later unit blank: the report states each unit of every stage it reached."). The units must end at a stage that decides the test: "Stage 1 of the acceptance table is not met with 6 units: enter the units of stage 2, 12 in all, the report states." (a plan: "Sample 1 of the sampling plan neither accepts nor rejects: enter the count of sample 2 the report states."). Units past a stage that decided the test are refused ("The acceptance table decided this test at stage 1 with the first 6 units: the report cannot state units of a later stage."; a plan: "Sample 1 of the sampling plan accepts: the report cannot state a further sample."), and so are units past a stage met on a table judged on its own, such as content uniformity or disintegration ("Stage 1 of the acceptance table is met with the first 10 units: the report cannot state units of a later stage."). Only a time point of a dissolution test whose other time points are tested on the same units (tests judged in stages of the same sample and method version) may state units past a stage met, which another time point may need; the time points then go on to a stage together at submission, and one with fewer units is told to "correct its contract laboratory result to state its units up to 12" (adding "(return it first)" when it is submitted). A single time point may not. Errors on a unit name it: "Unit 4: …", "Sample 1 has 50 units: it cannot hold 60 nonconforming units.".
- **Mass variation** requires exactly one reviewed, conforming result of the named assay for the same sample lineage, stability pull or reassessment. A result on hold cannot be used. The reported A must equal the reviewed value without rounding. For example, 99.00 matches 99.0, but 99.01 does not. A change of assay while the form is open gives "The assay result changed. Reload and check the report again."
- The record and audit keep A as entered, the reviewed test, code, value and unit with the report. Submission checks the same assay still counts before judging the masses. A replacement assay requires a correction even at the same value. Check the original report identifies that assay.
- **Correction of a test judged in stages**: states every unit recorded again and may add the units of a later stage the report reached; units recorded are never removed ("The result holds 30 units. A correction states each of them again and may add the units of a later stage the report reached; units recorded are never removed. A report that states fewer is recorded on a repeat of the test, once quality has recorded that this one cannot be completed."). A correction that adds no units is judged on all of them. A correction that adds units relies on the report for more than was accepted: it is checked against an approval again, as another report is (see below).
- **Reading validation** (above the form, nothing saved): "Replicate 1: A count must be a whole number of zero or more."; "Replicate 1: A less-than result needs a value greater than zero."
- **Not recorded here**: the contract laboratory's batch QC, instruments, reagent lots, analysts' qualification and calculation inputs. They stay in its report. The test is submitted and reviewed without a QC batch of this laboratory.
- **Stale page**: "Record changed. Reload and review before continuing."
- **Effect**: in one transaction every replicate is stored with you as recorder, together with the evidence relied on: the laboratory (code, name, location), the approval (CLA number, method, dates, evidence reference, scope, signing time) and the report (number, date). One acceptance is added to the lists on the laboratory and approval records. The test revision and the revision of the lot (or, for a stability test, the pull) rise by 1 and `contract_result.recorded` is audited.
- **Correction**: replaces the whole result. A reason is required. Every replicate gets a new row linked to the one it supersedes, carrying that reason; the originals stay visible, struck through. "The correction changes nothing." when the laboratory, the report, where it is kept, every replicate and any assay evidence are the same. `contract_result.corrected` is audited with the result before and after. Only an Open test can be corrected: a reviewer returns a submitted test first.
- **Correction of the same report**: when the laboratory, report number, report date and reviewed assay stay the same and no unit is added, the correction keeps the evidence already frozen on the result. The approval is not checked again and no acceptance is added to the lists on the laboratory and approval records. This also works after the approval was revoked, so a transcription error can still be fixed.
- **Correction needing a new acceptance**: adding units, changing the laboratory, report number or date, or relying on a different assay is a new acceptance. It is checked against an approval exactly as a first entry is, is refused and audited when none covers it, and adds a row to those lists.
- **Independence**: whoever records or corrects the report is an author of the result. They cannot review the test ("You cannot review your own test.") or sign the lot's QC disposition, even with those roles. Recording or signing the laboratory's approval is not authorship: a Quality user who did so and also holds the analyst role may record a report under it.
- **After a revocation**: results already recorded stay. A correction can keep that approval only if the laboratory, report and reviewed assay stay the same and no units are added. The test record and the Sign review page show an "Approval revoked" notice, the lot's QC disposition signing page shows a warning, and the approval record lists the results that relied on it.
- **Certificate of analysis**: under the method the certificate prints "Tested by contract laboratory NAME, LOCATION. Report NUMBER dated DATE."
- **Not enforced by this page**: that the entry matches the report (the reviewer checks it against the report); the Scope text of the approval, for example the materials it covers (it is shown with the result on the test record for a person to check); the unit the report used.
- **Assumption**: relying on a contract laboratory's result under a signed approval for the method, matching that approval to the date of the report, and letting a correction of the same report keep the approval already relied on are design defaults of this product. They are not a statement of what any regulation requires or permits.
- Validation errors show on the form with status 422; your entries are kept and nothing is saved. Unknown test: 404.
- **Count with an isolate**: a correction that leaves a count in CFU with no replicate showing colonies is refused when an isolate was picked from it ("LI-n was picked from this count: it keeps a replicate that shows colonies. A count corrected to no growth would leave the isolate without the colonies it came from."); nothing is saved.

## Related pages

- Test record (return target).
- [Contract laboratories](/laboratory/contract-laboratories/) (register and approvals).
- Contract laboratory approval record (lists the results that relied on it).
- [Testing: tests](/testing/)
