---
title: Add test to a specification version
urls: catalog:test_new
views: catalog.views.test_new
templates: catalog/form.html
models: catalog.SpecificationTest, catalog.SpecificationRevision, catalog.Method
reviewed: 2026-12-07
summary: Add one test to a draft specification version: its method, acceptance criterion and replication. Dissolution, content uniformity, mass variation and disintegration can be judged in stages, an inspection count by a sampling plan.
---

## Common tasks
### Add a numeric or count test
1. Enter the [[Code]] and [[Name]], and choose the [[Method]]. For a test that is for information only, clear [[Required for QC disposition]].
2. Choose the [[Result type]] and the [[Unit]], and enter a [[Lower limit]], an [[Upper limit]] or both. For a strict limit, clear its inclusive box.
3. To state the laboratory's uncertainty, enter [[Expanded uncertainty U]], [[Coverage factor k]] and [[Where U was evaluated]], and choose the [[Decision rule]].
4. Give the [[Reason for change]] and select [[Add test]]. The version page opens.
### Add a qualitative test, such as disintegration judged in stages
1. Enter the [[Code]], [[Name]] and [[Method]], and choose Qualitative (expected outcome) in [[Result type]].
2. Choose the [[Expected outcome]] and enter the approved wording in [[Criterion]].
3. For disintegration, choose Conforms, state the time and medium in [[Criterion]] and choose the disintegration table in [[Acceptance table in stages]].
4. Give the [[Reason for change]] and select [[Add test]].
### Add a dissolution test judged in stages
1. Choose Numeric with limits in [[Result type]], the unit % or % of label claim, and enter [[Round to decimals before comparison]].
2. Enter Q as the [[Lower limit]] only, a stated range as one or both limits, or the acid-stage limit as the [[Upper limit]] only.
3. Choose the matching table in [[Acceptance table in stages]], give the [[Reason for change]] and select [[Add test]].
### Add a content uniformity or mass variation test
1. Choose Numeric with limits, the unit % of label claim, and 1 or more in [[Round to decimals before comparison]].
2. Enter L1 (15.0 unless the monograph states otherwise) as the [[Upper limit]] only.
3. Choose the content-uniformity or mass variation table in [[Acceptance table in stages]]. For mass variation also set [[Masses weighed in]] and [[Assay line]].
4. Fill [[Target content T]] or L2 only to change 100.0 or 25.0. Give the [[Reason for change]] and select [[Add test]].
### Add an inspection count judged by a sampling plan
1. Choose Count (whole number) in [[Result type]] and the unit count, and enter the accept number of the last sample as the [[Upper limit]] only.
2. Choose single or double sampling in [[Acceptance table in stages]], and what [[The plan counts]].
3. Enter the [[Sample size]]; for double sampling also [[Accept number of the first sample]], [[Reject number of the first sample]] and [[Second sample size]].
4. Give the [[Reason for change]] and select [[Add test]].
## Good to know
- The method list offers every method. Approval needs an approved version of it that applies when the specification takes effect.
- A method that calculates its result needs a numeric test in its unit. A method that counts plates or tubes cannot be judged in stages.
- Limits are stored exactly as entered; leave [[Round to decimals before comparison]] blank to compare the exact value. Guarded acceptance moves each limit inside by U, simple acceptance does not.
- A table in stages sets the replicates to stage 1's units (6; 10 for content or mass variation; one count for a plan) and judges them by it. Its limits are those of its last stage.
- A test cannot be edited: remove it and add it again. Adding a test makes you an editor of the draft, so you can no longer approve it.

## Purpose

Adds one test line (method, acceptance criterion, replication) to a draft specification version.

## Who can use it

- Sign-in required. **quality** role only; others receive 403 Forbidden.
- The **admin** role alone does not grant this page: opening or submitting it returns 403 Forbidden. An administrator who also holds the quality role acts with that role only, with no exception to the independence rules.
- Only drafts accept tests. For an approved or withdrawn version you are redirected back to the version with the message "Tests can only be added to a draft version."

## Layout

- **Breadcrumbs**: Specifications and methods, specification code, "Version N", Add test. Title: "Add test ·" and the version.
- **Intro**: "Numeric and count tests need a unit and at least one limit; count limits are whole numbers. Qualitative tests need the expected outcome and the criterion wording. A numeric test such as dissolution or content uniformity, or a qualitative disintegration test, can be judged in stages by a harmonised acceptance table, and a count of an inspection by a single or double sampling plan with accept and reject numbers. A numeric test can state the laboratory's expanded measurement uncertainty with the decision rule its results are judged by. Values are stored exactly as entered decimals."
- **Form sections**: Test, Replication, Acceptance criterion, Measurement uncertainty and decision rule, Change control.
- **Buttons**: **Cancel** and **Add test**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Add test** | Draft version | Quality | Adds the line; shows "Test <code> added to <version>." and returns to the version page |
| **Cancel** | Always | Quality | Returns to the version |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Code | `SpecificationTest.code` | Slug, max 80 | Yes | Help: "Stable test code, e.g. assay or identity." Unique within the version. |
| Name | `SpecificationTest.name` | Text, max 160 | Yes | Test name. |
| Method | `SpecificationTest.method` | Type-to-search choice of the methods (searches code and title) | Yes | Method used for the test. |
| Position | `SpecificationTest.position` | Integer 1 to 999 | Yes | Display order; defaults to the current test count plus one. |
| Required for QC disposition | `SpecificationTest.required` | Checkbox, default on | No | Required tests must be complete before QC disposition; unticked means information only. |
| Replicates | `SpecificationTest.replicates` | Integer 1 to 10, default 1 | Yes | Help: "Determinations averaged into the reportable value." |
| Each replicate must meet the limits | `SpecificationTest.replicate_limits` | Checkbox, default on | No | Numeric and count: every replicate must conform, not only the mean. Help: "Numeric and count tests. Every replicate of a qualitative test must match the expected outcome, unless the disintegration table judges its units." |
| Maximum retests | `SpecificationTest.max_retests` | Integer 0 to 3, default 0 | Yes | Help: "Allowed only under an approved investigation; 0 allows none." |
| Result type | `SpecificationTest.result_type` | "Numeric with limits", "Count (whole number)" or "Qualitative (expected outcome)" | Yes | Decides which criterion fields apply (see the help text on the field). |
| Unit | `SpecificationTest.unit` | Controlled list (for example %, mg/g, ppm, CFU/g, pH); "—" for none | Numeric and count: yes | Help: "Numeric and count tests only." Free-text units are not allowed. |
| Lower limit | `SpecificationTest.lower_limit` | Decimal, up to 20 digits, 8 decimals | Numeric and count: one limit at least | Lower acceptance bound. Count limits are whole numbers of 0 or more. |
| Lower limit is inclusive (≥) | `SpecificationTest.lower_inclusive` | Checkbox, default on | No | Help: "Clear for a strict limit (>)." |
| Upper limit | `SpecificationTest.upper_limit` | Decimal, same format | Numeric and count: one limit at least | Upper acceptance bound. |
| Upper limit is inclusive (≤) | `SpecificationTest.upper_inclusive` | Checkbox, default on | No | Help: "Clear for a strict limit (<)." |
| Round to decimals before comparison | `SpecificationTest.reporting_decimals` | Integer 0 to 8 | No; yes with a dissolution or content-uniformity table; blank with a sampling plan | Help: "Numeric and count tests only. Leave blank to compare the exact recorded value." With a table in stages each unit and the mean of the units (for content uniformity, the acceptance value) are rounded half up to it. |
| Acceptance table in stages | `SpecificationTest.stages` | "None: judged on its replicates"; "Quantity Q: immediate release, or the buffer stage of delayed release"; "Stated range at one time point: extended release"; "Acid stage: delayed release"; "Uniformity of dosage units by content uniformity: acceptance value"; "Uniformity of dosage units by mass variation: masses and the assay result"; "Disintegration: 6 units, then 12 more, at least 16 of 18 conforming"; "Sampling by attributes, single: one sample, accept and reject numbers"; "Sampling by attributes, double: a second sample when the first does not decide" | No | Builds the harmonised table (dissolution: JP 6.10, Ph. Eur. 2.9.3, USP <711>; content uniformity and mass variation: JP 6.02, Ph. Eur. 2.9.40, USP <905>; disintegration: JP 6.09, Ph. Eur. 2.9.1, USP <701>) from the line's limits, or for disintegration from its expected outcome, or the sampling plan from the numbers below, and stores it with the line. See Rules. |
| The plan counts | `SpecificationTest.stages` (counts) | "Nonconforming units" or "Nonconformities"; "—" for none | Sampling plan: yes | Help: "Sampling by attributes only. Nonconforming units: each unit conforms or not, so a sample holds at most as many as its units. Nonconformities: every one found, several possible in one unit." |
| Sample size | `SpecificationTest.stages` (sample) | Integer 1 to 10000 | Sampling plan: yes | Help: "Sampling by attributes only: the units inspected in the sample, or in the first sample of a double plan. From the laboratory's approved plan." |
| Accept number of the first sample | `SpecificationTest.stages` (accept) | Integer 0 to 100000 | Double sampling: yes | Help: "Double sampling only (Ac1): the first sample accepts with at most this count." |
| Reject number of the first sample | `SpecificationTest.stages` (reject) | Integer 1 to 100000 | Double sampling: yes | Help: "Double sampling only (Re1): the first sample rejects with this count or more; a count in between asks for the second sample." |
| Second sample size | `SpecificationTest.stages` (sample) | Integer 1 to 10000 | Double sampling: yes | Help: "Double sampling only: the units of the second sample. The upper limit is the accept number (Ac2) of the count found in both samples, which rejects with one more." |
| Target content T | `SpecificationTest.stages` (reference target) | Decimal, % of label claim | No | Help: "Content uniformity and mass variation only, in % of label claim: the target content per unit at manufacture. Blank applies 100.0." |
| L2, largest deviation of a unit from M | `SpecificationTest.stages` (deviation percent) | Decimal, percent | No | Help: "Content uniformity and mass variation only, in percent: at the last stage no unit lies below (1 − L2 × 0.01) M or above (1 + L2 × 0.01) M. Blank applies 25.0." |
| Masses weighed in | `SpecificationTest.stages` (mass unit) | Choice "—", mg or g | Mass variation: yes | Help: "Mass variation only: each unit is recorded as its mass (a capsule's net contents, the liquid removed from a container), and its content is estimated from it and the assay result A." |
| Assay line | `SpecificationTest.stages` (assay line) | Test code, slug, max 80 | Mass variation: yes | Help: "Mass variation only: the code of the line of this specification version whose result is A, the assay of a representative sample in the same unit, e.g. assay. It must be numeric, judged on its replicates and, when this test is required, required too." |
| Decision rule | `SpecificationTest.decision_rule` | "Simple acceptance" (default) or "Guarded acceptance (guard band of U)" | No (Simple acceptance when left empty) | Help: "Numeric tests with U only. Simple acceptance judges results against the limits as stated. Guarded acceptance moves each limit inside by U: a result conforms only when it lies at least U inside every limit. Use the rule agreed for this specification; pharmacopoeial limits apply as stated." |
| Expanded uncertainty U | `SpecificationTest.uncertainty` | Decimal, up to 20 digits, 8 decimals, greater than 0, in the test's unit | Guarded acceptance: yes | Help: "Numeric tests only: the expanded measurement uncertainty the laboratory evaluated for this test at the limits, in the test's unit. Leave blank to state none." |
| Coverage factor k | `SpecificationTest.coverage_factor` | Decimal 1 to 10, up to 3 decimals | With U: yes | Help: "With U: the coverage factor U was expanded with, from 1 to 10; usually 2." |
| Where U was evaluated | `SpecificationTest.uncertainty_basis` | Text, max 200 | With U: yes | Help: "With U: the laboratory's record of the evaluation, e.g. uncertainty budget UB-12 rev 3." |
| Expected outcome | `SpecificationTest.expected_result` | Conforms, Absent or Present; "—" for none | Qualitative: yes | The outcome that conforms. Analysts record Conforms or Does not conform (expected Conforms), or Absent or Present (expected Absent or Present). |
| Criterion | `SpecificationTest.expected_text` | Text, max 160 | Qualitative: yes | The approved wording, e.g. "White crystalline powder" or "Not detected in 25 g". Shown with the outcome, e.g. "Absent: Not detected in 25 g". |
| Reason for change | audit event reason | Text, max 2000 | Yes | Stored in the audit event. |

## Rules and hidden logic

- **Numeric and count tests**: "A numeric test needs a unit." (or "A count test needs a unit."), "Enter at least one limit.", "The criterion text applies only to qualitative tests.", "The expected outcome applies only to qualitative tests.", "The upper limit must not be below the lower limit.", and for equal limits "Equal lower and upper limits must both be inclusive; otherwise no result can conform." A numeric or count test with two limits and [[Round to decimals before comparison]] is refused when no rounded value lies within them: "No result rounded to N decimal places lies within these limits (…): widen the limits or round the results to more places."
- **Count tests**: "Count limits must be whole numbers of 0 or more." Results are recorded as whole numbers, or as less than a value (for example "<10") on the testing pages.
- **Measurement uncertainty and decision rule**: a line states U, k and where U was evaluated together, or none of them. Refused: "Guarded acceptance needs the expanded uncertainty U."; "Applies only with the expanded uncertainty U." (k or where U was evaluated without U); "Enter the coverage factor k."; "Name the record where U was evaluated."; "Only a numeric test states a measurement uncertainty and a decision rule."; "A test judged in stages is judged by its table; it states no measurement uncertainty or decision rule."; U not greater than zero; k outside 1 to 10; "A guard band of U = … inside both limits leaves no result that could be accepted (from … to …)." or, at the rounding precision, "… leaves no result rounded to N decimal places that could be accepted (…)."; and, under guarded acceptance, a U with more decimals than [[Round to decimals before comparison]] ("Under guarded acceptance, state U to at most the N decimal places results are rounded to, …"). A one-sided limit is not checked this way. A method with an approved version that counts on plates or in tubes is refused: "A result counted on plates or in tubes states no measurement uncertainty or decision rule here: its uncertainty is not stated in the unit of the count." The database refuses an incomplete rule too, and approval checks it again. The software evaluates no uncertainty: U is the laboratory's own. The acceptance criterion then ends "; guarded acceptance, U = 0.8 % (k = 2): accepted from 95.8 to 104.2 %" or "; simple acceptance, U = 0.8 % (k = 2)". Guarded acceptance applies to the reportable value after rounding, to each replicate where the line judges replicates, and to a less-than reading.
- **Qualitative tests**: "Choose the expected outcome.", "Enter the criterion, e.g. Absent in 25 g.", "Qualitative tests have no numeric limits.", "Rounding applies only to numeric and count tests." The two inclusive boxes and "Each replicate must meet the limits" do not apply: the form stores them as set whatever you tick, except that the disintegration table clears "Each replicate must meet the limits", since the table judges the units.
- **Mass variation** (a table of the acceptance value of contents estimated from masses): needs a numeric test in % or % of label claim like content uniformity, with T, L2, L1 (the upper limit) and 10 replicates as there. [[Masses weighed in]] must be mg or g ("Choose the unit the masses are weighed in: mg or g.") and [[Assay line]] a test code ("Choose the assay line whose result is A."); either with another table: "Applies only to the table of mass variation."; the test's own code as the assay line: "The assay result A of mass variation comes from another line." The table reads "Mass variation: …; masses in mg, assay result A of test assay". The assay line itself is checked at approval of the version (see Specification version).
- **Acceptance table in stages**: the dissolution and content-uniformity tables need a numeric test in % or % of label claim ("Only a numeric test is judged in stages by this table."; "The tables in stages are stated in percent of the labelled content; use the unit % or % of label claim."); the disintegration table a qualitative test expected to conform ("The disintegration table judges a qualitative test whose expected outcome is Conforms."), with no unit or limits. Disintegration: stage 1, 6 units, each conforming; stage 2, 12 more, at least 16 of 18 conforming; three of the first six that do not conform decide the test without stage 2. Its name is "Disintegration: 6 units, then 12 more". Q: "State Q as the lower limit, with no upper limit." Stage 1, 6 units, each ≥ Q + 5; stage 2, 6 more, mean of 12 ≥ Q and no unit < Q − 15; stage 3, 12 more, mean of 24 ≥ Q, at most 2 units < Q − 15, no unit < Q − 25. Stated range: "State the range as the limits." Stage 1 each unit within it; stage 2 mean of 12 within it and no unit more than 10 outside it; stage 3 mean of 24 within it, at most 2 units more than 10 outside it and none more than 20 outside it. Acid stage: "State the acid-stage limit as the upper limit, with no lower limit." and "The acid-stage limit must be below 25 %." Stage 1 no unit above the limit; stages 2 and 3 mean of 12 or 24 not above it and no unit above 25. Content uniformity: "State L1, the largest acceptance value allowed (15.0 unless stated otherwise), as the upper limit, with no lower limit." and "L1 must be greater than 0 and at most 100."; T "must be greater than 0 and at most 200" and L2 "must be greater than 0 and less than 100", each shown under its own field; T or L2 with another table, or with none: "Applies only to the tables of content uniformity and mass variation." Stage 1, 10 units, acceptance value |M − mean| + 2.4 s ≤ L1; stage 2, 20 more, acceptance value of 30 with k = 2.0 ≤ L1 and no unit below (1 − L2 × 0.01) M or above (1 + L2 × 0.01) M, M being the mean held between 98.5 and the greater of 101.5 and T. L1, L2 and T are written with at least one decimal (15 becomes 15.0) in the table's name, for example "Content uniformity: acceptance value L1 = 15.0, L2 = 25.0, T = 100.0 % of label claim". Every bound includes its boundary. The form sets **Replicates** to the units of stage 1 (6, or 10 for content uniformity) and clears **Each replicate must meet the limits**, also for disintegration; the server then refuses a line whose rounding, limits or replicates do not fit the table ("A test judged in stages rounds each unit and the mean before comparison; enter the decimals." (the acceptance value for content uniformity), "The acceptance value is rounded to at least 1 decimal place, as L1 states it.", "The limits of a test judged in stages are those of the mean at its last stage, both inclusive." (of the acceptance value for content uniformity), "A test judged in stages takes the 6 units of its first stage as its replicates, judged by the table only.") and a method with an approved plate count ("A test counted on plates or in tubes is not judged in stages."). The same checks run again at approval and when testing freezes the requirement.
- **Sampling by attributes**: a count test in the unit count ("A plan of sampling by attributes judges a count in the unit count."), not rounded ("A count judged by a sampling plan is not rounded."), whose [[Upper limit]] is the accept number of the last sample, inclusive, with no lower limit ("State the accept number of the last sample as the upper limit, inclusive, with no lower limit."; "The accept number is a whole number from 0 to 99999."). Single sampling: the sample accepts with at most the accept number and rejects with one more; its name is "Single sampling: N units". Double sampling: the first sample accepts with at most its accept number, rejects at its reject number or more, and a count in between asks for the second sample; the count found in both accepts with at most the upper limit and rejects with one more; its name is "Double sampling: N units, then M more". Refused: "Choose what the plan counts.", "Enter the sample size.", "Double sampling states it." (a first-sample number or the second sample size missing), "Applies only to double sampling." (those fields with single sampling), "Applies only to a plan of sampling by attributes." (any plan field with another table or none), "Sample 1 is followed by another: its reject number is at least its accept number plus two, or the next sample is never inspected.", "Sample 2 accepts with at most N: a count of M sent on by sample 1 could never be accepted. Its accept number is at least the reject number of sample 1 less one.", and for nonconforming units "Sample N: a reject number of R nonconforming units is more than the M units inspected." The form sets **Replicates** to 1 and clears **Each replicate must meet the limits**; the server refuses a line that does not fit ("The upper limit of a count judged by a sampling plan is the accept number of its last sample, inclusive, with no lower limit."). The numbers are the laboratory's, from its approved plan: no table of sample sizes or acceptance quality limits is built in, and the sample size does not follow the lot size.
- **Other**: "This test code is already on the revision." "Use 1 to 10 replicates." "Use 0 to 3 retests." "Only draft revisions can be changed." (if the version stopped being a draft meanwhile). The database repeats the basic shape (unit and a limit for numeric and count; criterion and no limits for qualitative) as constraints; the outcome, equal-limit and whole-number rules are checked by the server here and again at approval.
- **Effect**: the record revision of the version increases by 1; audit event `specification_revision.test_added` with the line content (with its table in stages, when it has one) and your reason.
- **Not enforced by this page**: the Method list offers every method, approved or not. Approval later requires an approved method version effective at the specification's start.
- **Form behaviour**: the page shows "Fields marked * are required. The change is recorded in the audit trail with your reason." An invalid or refused submission returns the form with status 422, keeps your entries and shows an error summary ("Check the highlighted field(s) below. Your entries were kept.") plus refusals from the server as form-level errors.

## Related pages

- Specification version (record page).
- [Methods](/catalog/methods/)
