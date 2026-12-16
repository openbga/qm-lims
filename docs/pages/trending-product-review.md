---
title: Product review
urls: trending:product_review
views: trending.views.product_review
templates: trending/product_review.html
models: catalog.Material, quality.Lot, quality.SupplierResultAcceptance, analytical.AnalyticalTest, analytical.Investigation, trending.Chart, trending.Evaluation, stability.ShelfLifeEvaluation, stability.StabilityReport, impact.Assessment, quality.Reassessment, reporting.ReportVersion, suppliers.Reconfirmation, stability.Protocol, stability.Study, stability.ProductionFacts, stability.NoProduction
reviewed: 2026-12-16
summary: Review one material's lots, test statistics, investigations, stability results and yearly enrolment, alerts, changes and certificates. Quality, auditors and administrators can read and export the data.
---

## Common tasks

### See the data for a material

1. Choose the material in [[Material]]. The period already shows the twelve months ending today.
2. Change [[From]] or [[To]] if the review covers another period.
3. Select [[Show data]].

### Check the results of a test across the lots

1. Show the data for the material and period.
2. Read [[Results by test]]: how many reviewed results each test has, how many do not conform, and the minimum, maximum, mean and standard deviation.

### Check the yearly stability programme

1. Look for [[Ongoing stability]] after [[Results by test]].
2. Compare the count against the rule for each manufacture year and packaging type. Read the reason a study is left out.
3. Check late starts and additional work. The same count repeats for every study on a line.

### Check a complaint or return

1. Find the event number under [[Additional testing]]. Check the lot, sample and comparison with the results at release.
2. Open the AT-n record to read the results and any follow-up. Open the lot number to check the original decision.

### Take the data to the review

1. Show the data for the material and period.
2. Select [[Export data]] and give the purpose on the form that opens. See Export review data for the package.
3. Read [[Kept in the quality system, not here]] and collect those records separately.

## Good to know

- Only quality, auditor and admin see the page and its tab. Analysts and reviewers get 403.
- Lots count by receipt or decision in the period. Stability results, alerts, version changes, reassessments and additional testing count by their own dates.
- Statistics use reviewed results of lot testing only. Reassessments and additional testing appear separately in the export.
- The page only reads the record. It does not judge whether the product or process is in control, and it holds no complaints, returns, recalls, process changes or equipment qualification.
- With only [[From]] the period runs a year from it, at most to today; with only [[To]] it is the year ending then.

## Purpose

Collects, for one material and one period, what the laboratory's records hold that a periodic product review draws on, and offers it as an export. It is derived from the record each time; nothing is stored and nothing changes.

## Who can use it

- Sign-in required. Roles that can open the page: **admin**, **auditor** and **quality**, the roles that read the audit trail. Others receive 403 and do not see the **Product review** tab.
- **Export data** shows to the same three roles. The server checks the role again on the export.

## Layout

- **Section tabs**: Charts, Evaluations, Flora and Product review (current). In the sidebar the page sits under Trends.
- The header shows "Product review", an introduction and **Export data** once a material with data is shown.
- **Material and period** panel: the filter row Material, From, To with **Show data** and, when a material is chosen or the period is not the default, **Clear all**. The note reads "The review covers the material at every stage. Dates are local days in the deployment time zone; a period is at most 1,096 days, three years." Below it:
  - no material: "Choose a material";
  - an invalid entry: "The data cannot be shown" ("Correct the field marked above, or select Clear all for the twelve months ending today.");
  - nothing recorded: "Nothing was recorded for this material in the period";
  - otherwise the facts Material, Period, Lots in the review and one count for each lot status present (for example Released, Rejected, Quarantine).
- **Results by test** panel: one row per stage and test code, with columns Test (code, then name and unit), Stage, Results, Not conforming, Minimum, Maximum, Mean, Standard deviation and Acceptance criteria. Empty state "No reviewed result" ("None of the lots in the review has a reviewed result yet.").
- **Ongoing stability** appears when the material has yearly lines or studies with recorded manufacture years in scope.
- **Additional testing** lists records opened or concluded in the period, in order of opening. It appears only when there is a record to show. The footer offers 25, 50 or 100 rows per page. Changing the page leaves the material and dates in place.
- **What the export holds** panel: one row per file with File and what it holds (the file name, with what it holds beneath) and Rows.
- **Kept in the quality system, not here** panel: always shown. It lists the records this system does not hold: complaints, quality-related returns and recalls and their investigations; deviations and nonconformances other than the laboratory's investigations and impact assessments, and the effectiveness of corrective and preventive actions; changes to the manufacturing process, marketing authorisation variations and post-marketing commitments; the qualification status of plant equipment and utilities; contractual arrangements, and the review's own evaluation, conclusions and actions.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Show data** | Always | Admin, auditor, quality | Reads the data for the material and period in the form; the choices are kept in the address |
| **Clear all** | A material is chosen or the period is not the default | Admin, auditor, quality | Returns to the page with no material and the default period |
| AT-n or lot number | A row under Additional testing | Admin, auditor, quality | Opens the additional testing record or the released lot |
| **Export data** | A material is chosen and the review is not empty | Admin, auditor, quality | Opens Export review data for the same material and period |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Material | `Material.pk` | Remote select; shows code · name; empty choice "Choose a material" | No | The material or product reviewed, at every stage. Nothing is shown until one is chosen |
| From | — | Date | No | First local day of the period |
| To | — | Date | No | Last local day of the period, included |
| Period | — | Date range | — | First and last days in the laboratory’s date format. Enter **From** and **To** as YYYY-MM-DD. |
| Lots in the review | `Lot.pk` | Count | — | Lots of the material received or decided in the period |
| Lot status counts | `Lot.state` | Count for each status | — | Lots in the review by their current status |
| Test | `AnalyticalTest.test_code` | Code, then name and unit | — | The test, from the requirement it was judged against |
| Stage | `Lot` assignment stage | Label | — | The stage of the lot's current requirement assignment; "—" when none |
| Results | — | Count | — | Reviewed results of the test and stage; beneath, how many were reported as less than a value |
| Not conforming | `AnalyticalTest.conforms` | Count | — | Reviewed results that do not conform; shown red when above zero |
| Minimum, Maximum | `AnalyticalTest.reportable_display` | Numbers | — | Lowest and highest numeric value, as reported |
| Mean, Standard deviation | — | Numbers | — | Of the numeric values; the deviation is the sample one (n − 1) and is empty for one value |
| Acceptance criteria | `AnalyticalTest.requirement` | Text | — | Distinct criteria the results were judged against, from the requirement frozen on each test |
| Year and packaging, Rule, Distinct lots and Status | `Protocol.annual_batches`, `ProductionFacts.year`, `Study.packaging` | Local year, version and counts | When present | Each whole manufacture year touched by the period. The demonstration marks its synthetic prior year |
| Lot, Study, Time zero and Enrolment | `Study.lot`, `Study.identifier`, `Study.state`, `Study.start_date`, `Study.additional_reason` | Text and date | When present | Current state, actual start and contribution to the yearly line |
| Record, Status, Lot, Event, Sample and Comparison with release | `Reassessment.id`, `state`, `lot`, `event_number`, `event`, `sample_reference`, `origin`, `outcome` | Identifiers and text | When present | The event and sample identify the additional testing. An open record shows Awaiting comparison. A signed record shows Results agree or Results differ |
| File and what it holds, Rows | — | Text, count | — | The export's files, what each holds and how many rows each would hold |

## Rules and hidden logic

- **Additional testing** shows the signed comparison separately from release statistics. The export includes all matching records, even those on other pages. Open `additional-testing.csv` for each event opened or concluded in the period, its sample, state, signed conclusion and any assessment or explanation. Match AT-n to the Work column of `results.csv`.

- **Supplier comparisons.** The package includes `supplier-comparisons.csv` with a row per compared result signed in the selected period for this material, even if receipt fell outside it. Both confirmed and failed comparisons include the lot, supplier, qualification, certificate, sample, results and their specification outcomes, signer, time and reason. **Lab minus supplier** holds the signed difference when available. New comparisons keep an estimated result as shown and leave the difference blank.

- **Ongoing stability** shows the current position for whole manufacture years touched by the period, even if a review covers only part of a year. A lot or study can appear here outside the receipt and decision period. A late study counts for the manufacture year its facts support. Additional studies, repeats of a counted lot and packaging mismatches have their own explanations.
- Each study has one row. A start before the recorded manufacture date or year stays in the table with the reason it cannot count. A line without studies has one row. Repeated counts belong to the whole line and must not be added together. An unplaced study has no manufacture year and remains on its protocol.
- **Period**: with neither date, the twelve months ending today (the day after the same date a year earlier, to today; 29 February counts as 28 February). The fields show those dates. From alone gives a year from it, at most to today (never before From). To alone gives the year ending then. Dates are local days in the deployment time zone.
- **Period limits**: "The period ends before it starts." when To is before From; "Choose a period of at most 1,096 days." when the period is longer (1,096 days counted from the first to the last day). An invalid entry shows no data.
- **Which lots**: lots whose current requirement assignment names the material; a lot never assigned is matched by the material it was received as, when that equals the material's code or name (any case). The lot is in the review when it was recorded in the system (received) in the period or its release, rejection or cancellation was signed in the period. The lots file shows both the moment it was recorded and the date received on its receipt record, the retest date in force (a reassessment's, after one) and the reason and grounds of a rejection.
- **What counts by its own date**: stability results of the material's protocols count when their review was signed in the period; investigations of those results when opened or closed in the period; out-of-trend alerts when the result's review was signed in the period; shelf-life evaluations when concluded in the period; stability reports and protocol summaries when signed in the period, if the report's protocol version or that of a study it holds is of the material; versions of specifications, methods and sampling plans when approved, taking effect or ceasing to apply in the period; reassessments and additional testing of the material's lots, with their tests and investigations, when started or decided in the period. Certificates of the lots in the review, supplier results proposed in place of their tests and impact assessments naming a lot or a result listed are included whatever their date.
- The laboratory’s number format applies to lot, result and file row counts, including counts by status. Reported values, statistics and acceptance criteria keep their original formats.
- **Statistics**: only reviewed results of the lot testing of the lots in the review, grouped by stage, test code, unit and result type. Minimum and maximum are shown as reported. Mean and standard deviation are computed exactly and rounded half up to two decimals beyond the test's reporting precision (six decimals when the test reports exact values). Results with a value reported as less than (one replicate or more) and qualitative results are counted, not averaged.
- **Results file**: the export's results file lists the tests of the lots in the review and of the listed reassessments and additional testing, in every state (open, awaiting review, reviewed, invalidated, superseded, not completed), with a Work column (Lot testing, Reassessment RA-n or Additional testing AT-n).
- **Read once**: the data is read in one repeatable-read, read-only transaction, so it is consistent at one instant.
- **Permissions**: roles are checked on the server for every request. Admin is one of the three roles, as for reading the audit trail.
- **Audit**: showing the page writes nothing. Exporting is recorded (see Export review data).

## Related pages

- Export review data (from **Export data**)
- [Charts](/trends/), where the out-of-trend alerts arise
- [Evaluations](/trends/evaluations/)
