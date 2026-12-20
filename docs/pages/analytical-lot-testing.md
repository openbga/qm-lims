---
title: Lot testing
urls: analytical:lot_testing
views: analytical.views.lot_testing
templates: analytical/lot_testing.html, analytical/_test_status.html, analytical/_investigation_status.html
models: sampling.SampleSource, quality.Lot, quality.Sample, quality.SupplierResultAcceptance, analytical.AnalyticalTest, analytical.Investigation
reviewed: 2026-12-20
summary: One lot's analytical evidence by sample: what still blocks QC disposition, each sample's tests, supplier results accepted in place of tests, and investigations.
---

## Common tasks
### Assign tests to individual containers
1. Under [[Tests for each sampled container]], check which lines need individual results. Select [[Assign container tests]] to add missing tests for eligible samples.
2. Read any holds. After receipt or further sampling, use the same action again.
3. Use [[Assign required tests]] on a separate lot sample or permitted composite for ordinary requirements. [[Assign supplementary tests]] on a composite gives extra evidence only.
### Assign the required tests to a sample
1. In the sample's card, select [[Assign required tests]]. Analysts see it only while a lot in Quarantine has requirements ready for testing.
2. Requirements that cannot be tested yet are reported as held and stay listed as blockers.
### Check what still blocks QC disposition
1. Read [[Analytical evidence for QC disposition]]: [[Blocked]] lists each open item, and [[Complete]] means nothing is left.
### Open a test or an investigation
1. Select a test number in a sample's card, or an investigation number under [[Investigations]].
### See why a sample takes no tests
1. Read the note in the sample's card where [[Assign required tests]] would be. Select [[Receipt and storage]] to open the sample's record.
1. With no samples, select [[Lot record]] and add a sample there before assigning tests.
## Good to know
- Complete is laboratory evidence only. QC disposition is a separate signed decision and does not mean manufacturer release.
- Assigning again never duplicates a test: a requirement with a test in progress or reviewed for that sample gets nothing.
- A requirement answered by an accepted supplier result gets no test. A test already assigned for it stays open and takes no result.
- An open investigation, or one that confirmed an out-of-specification result, blocks QC disposition of the lot. Tests of a stability pull of this lot's study never do.
- A sample whose receipt awaits quality assessment or was rejected takes no tests. Its card shows why instead of the button.

## Purpose

Show a lot's analytical evidence by sample, say what still blocks QC disposition, and let analysts assign the lot's required tests to each sample.

## Who can use it

- Sign-in required. Viewing requires **analyst**, **reviewer**, **quality**, **admin** or **auditor**; others receive 403.
- **Assign required tests** and **Assign container tests** require an analyst and a lot in Quarantine. If you lose the analyst role while the request waits, the server refuses the assignment and creates no tests.
- **Admin** or **auditor** alone see no assign button, and a posted assignment is refused with 403 before the sample or reason is read.

## Layout

- **Header**: "LOT testing", lot status (Quarantine or the lot's state), material, Rule set, Lot revision; **Lot record** button.
- **Analytical evidence for QC disposition**: either **Blocked** with the list "QC disposition cannot be approved until these are resolved:" or **Complete**.
- **Supplier results accepted in place of tests** (only when the lot has a signed acceptance that still stands), with their number: "These requirements are answered for the whole lot by a result stated on the supplier's certificate. They are not tested here; a test assigned for one stays open and takes no result while the acceptance stands.", then a table: Acceptance, Test, Supplier's result, Supplier certificate, Acceptance and specification, Accepted by.
- **Tests for each sampled container** lists marked codes. The sample card shows the container identifier as recorded or identifies a composite. A long lot, sample or container identifier can continue on the next line. A replacement sample can answer only through its original test.
- **One card per sample** (collection order): sample reference, test count, **Assign required tests**, collection time, the link **Receipt and storage** (opens the sample record), and a table: Test (with its kind as a tag when it is not an original: Retest, Resample, Rerun after QC failure, Repeat under replaced requirements, Repeat of a test not completed), Code, Status, Reportable, Acceptance and specification. Empty: "No tests assigned".
- **No samples**: "No samples recorded" with a **Lot record** link.
- **Isolates** (only when a test of the lot has an isolate; before Investigations): "Microorganisms picked from the lot's tests to be identified. The lot is released only once each has a reviewed identification." and a table Isolate (LI-n link), Test (test and code link, with the sample), Colony, Organism, State, oldest first.
- **Investigations**: list with status and trigger, or "No investigations".
- Collection times and **Viewed** use the laboratory time zone. Outside UTC, compare the offsets to tell repeated local times apart.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Assign container tests** | Individual samples on a marked quarantine lot | Analyst | Creates missing tests of each marked code on eligible individual samples |
| **Assign supplementary tests** | A recorded composite eligible for testing | Analyst | Creates extra tests of marked codes on the composite. They cannot answer individual requirements. |
| **Assign required tests** (per sample) | Lot is Quarantine with requirements ready for testing, user is an analyst and the sample’s receipt does not hold its tests | Analyst | Posts to this page; creates the missing original tests for that sample and a linked repeat for each requirement whose tests were all superseded; redirects back here |
| **Lot record** | Always | Any viewer | Opens the quality lot record |
| Test and investigation links | Rows present | Any viewer | Open the test or investigation |
| Acceptance link (SRA-n) | A supplier result is accepted in place of a test | Any viewer | Opens the supplier result acceptance record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Expected revision | `Lot.revision` | Hidden integer | Group assignment | The displayed lot revision must still be current. |
| Rule set | `Lot.rules` | "code vN" | — | Rule revision of the lot |
| Lot revision | `Lot.revision` | Integer | — | Rises with every evidence change; a disposition opened earlier then becomes stale |
| Status | `AnalyticalTest.state`, `conforms` | Text | — | Open, "Not tested · supplier result" (an Open test whose requirement a supplier result is proposed or accepted for), Awaiting review, Reviewed · conforms, "Awaiting review · conditional pass" or "Reviewed · conditional pass" (a conforming result of a non-binary decision rule stated as a conditional pass), Out of specification (awaiting review or reviewed), Invalidated, "Superseded · requirements replaced", Not completed |
| Reportable | `AnalyticalTest.reportable_text` | Text with unit (no unit for qualitative tests) | — | As frozen at submission, e.g. "99.8", "<10" or "Absent"; "—" until submitted |
| Acceptance and specification | `AnalyticalTest.requirement` | Text | — | Acceptance text (for example "less than 0.10 %" or "Absent in 25 g (expected: Absent)") above the source and revision of the frozen requirement |
| Acceptance / Test / Supplier's result / Supplier certificate / Accepted by | `SupplierResultAcceptance` (SRA-n), `evidence`; acceptance signature | Link and text | — | The acceptance, the test name and code, the stated result with its unit, the supplier certificate number with the supplier's name, and the reviewer who signed the acceptance |
| Acceptance and specification (supplier result) | `SupplierResultAcceptance.evidence` | Text | — | Acceptance text above the source of the requirement the supplier's result was compared with |
| Reason (hidden) | `AuditEvent.reason` | Text | Yes | Fixed text: "Assign required tests from the lot's approved requirements" |
| Sample (hidden) | `AnalyticalTest.sample` | Sample of this lot | Yes | The card's sample; a sample of another lot, or a value that is not a whole-number ID of at most 19 digits, returns 404 |

## Rules and hidden logic

- For a sample-unit criterion, read the numbered results with the plan and the overall outcome. Satisfactory and Acceptable pass. Unsatisfactory opens an investigation and blocks QC release.

- When no approved requirements are available there is no assignment button. Check the hold in the evidence panel, even if the lot already has individual samples. A submission from an earlier lot revision is refused.
- Each received container belongs to its own sample. A deviation, a composite and a supplier result cannot provide missing individual evidence.
- Group assignment locks the lot and rechecks the displayed revision, current assignment and each sample’s eligibility. Assignment leaves a held sample for later and records an audit event for each new test. Each unmarked test needs one original lineage for the lot. A marked test needs one for every individual container. Supplementary tests still need review and any failed test opens an investigation.

- A correction to the receipt behind a lot inspection holds assignment until quality resolves it. An open form checks again when you submit.
- **Requirements come from a configured provider** of approved specifications; tests freeze the requirement and its hash at assignment, so later revisions do not change them. Not enforced by this page: which specifications are approved, or that the provider's data is correct. With no provider every requirement is held.
- **Assign**: needs an approved, effective rule set ("An approved, effective rule revision is required."; this also shows once the lot's rule set version was retired by a later approval, until the lot's requirements are assigned again, when it has no test yet, or replaced by quality, once it has); every additional rule set version frozen with the lot's requirements must be in force too, else nothing is assigned and the page shows, for each one, "Rule set RS-EU v1, which applies to this lot in addition to its own, is no longer in force. Assign the lot's requirements again, or have quality replace them once testing has started."; lot must be in quarantine ("Lot ... is no longer in quarantine."). Only supported requirements become tests; the others are listed as warnings "Held: ..." and appear as blockers. Existing tests are not duplicated: a requirement whose tests for this sample (the original and every linked rerun, retest, resample or repeat) include one Open, Awaiting review or Reviewed, or were closed by an investigation or a rejected batch, gets nothing. A requirement whose tests were all superseded when the lot's requirements were replaced gets a linked repeat (kind "Repeat under replaced requirements") of the last superseded test, on the sample that test was made on, under the current requirement. A requirement that a supplier result is proposed or accepted for gets no test; after that record is withdrawn, assign again to create the test. Messages: "Assigned N test(s) to REF."; when nothing was created and nothing is held, "Every required test is already assigned to this sample.". While a supplier result is proposed or accepted for a requirement of the lot: with tests created, also "No test was assigned for assay: a supplier's result is proposed or accepted in place of it." (the codes of such requirements that have no test for this sample); with nothing created and nothing held, "No test to assign: every requirement of this sample has a test or a supplier's result that stands for it." instead. A failed reason shows "Enter a reason to assign tests.".
- **Rule sets the lot is under**: the header shows the lot's own rule set only. Additional rule sets (policy with `applies_to`) apply through the lot's requirements and are listed on Lot requirements and sampling and on the lot record. A lot on an applicability hold, also one waiting for quality to decide requirements the specifications state differently, gets no tests; the hold reasons are listed as "Held: ...".
- **Lot's own tests only**: the page, its blockers and the lot revision count only tests assigned to the lot's samples. Tests of a stability pull of this lot's study name no lot, are not listed here, never block or change the lot, and are reached from the pull record.
- **Revision**: creating at least one test raises the lot revision by 1 and writes a `test.assigned` audit event per test (a repeat also records the test it repeats).
- **Isolate blockers**: "LI-1 from T-12 tamc, sample SMP-1 awaits identification." and "The identification of LI-1 from T-12 tamc, sample SMP-1 awaits independent review." Each isolate of the lot's tests with no identification, or whose current identification is not reviewed, blocks QC disposition.
- **Blockers** include open or confirmed investigations, tests that are incomplete, awaiting review or non-conforming, held requirements, and samples missing a required test or a reviewed conforming result. A result tested under a requirement whose content differs from the lot's current approved requirement never counts ("... was tested against a superseded requirement; ..."); a test whose requirement content is the same counts, also after the lot's requirements were replaced. A Superseded test blocks nothing and answers nothing; while its sample has no test under the current requirement the blocker reads "Sample REF has no CODE test under the lot's current requirements: the earlier test was superseded when they were replaced. Assign the required tests."
- **Supplier results in place of tests**: a signed acceptance that still stands answers its requirement for the whole lot. No sample then needs a test of it, and an Open test of it that holds no observation and no raw-data file and is in no QC batch is not counted as incomplete. Such a test shows "Not tested · supplier result", also after the lot is released, and takes no observation, contract laboratory result, raw-data file or QC batch. The same status shows while a proposal awaits acceptance, but then the test still counts as incomplete.
- **Supplier result blockers**: "SRA-1: the supplier's result for assay awaits acceptance by a reviewer."; "SRA-1: the accepted supplier result for assay no longer stands: REASONS. Withdraw it, then propose the supplier's result again or test the requirement in the laboratory."; the same for a proposal that no longer stands, for example after its qualification was revoked ("SRA-1: the proposal for assay no longer stands: REASONS. Withdraw it, …"); "SRA-1: the accepted supplier result for assay does not match the lot's current requirement or is not signed."; "assay has both a laboratory result and an accepted supplier result (SRA-1); withdraw the acceptance." A proposal, and an acceptance that no longer stands, are not listed in the card of accepted results.
- **Samples are still needed**: accepted supplier results answer requirements, not sampling. The lot's QC disposition still needs a sample with its sampling record. This is a design default of this product.
- **Complete** means every required test has a reviewed, conforming result and no investigation is open; with accepted supplier results the page says "Every requirement has a reviewed, conforming result or an accepted supplier result, and no investigation is open." This is laboratory evidence only; QC disposition is a separate signed decision and does not mean manufacturer release.
- Resample or rerun-only samples answer for the sample they replace.
- **Receipt of the sample**: the card shows the reason in place of **Assign required tests**, and the server refuses the assignment with it, when the sample's receipt found a deviation not yet assessed ("The receipt of sample <ref> found a deviation that awaits quality assessment. It takes no tests until quality accepts it."), when it was rejected (the notice identifies any rejected individual container and explains why it still blocks QC release), or when the lot's rule set requires the receipt and none is recorded for a sample with no tests ("Rule set <code> requires the receipt of each sample in the laboratory before its first tests. Record the receipt of sample <ref>."). The same applies to a resample or a repeat on another sample. A rejected sample cannot supply a result. Another sample cannot replace a rejected individual container. For other lots with every sample rejected, sample the lot again.

## Related pages

- [Testing: tests](/testing/)
- [Material lots](/lots/)
- Lot record, Test record, Investigation record.
- Lot requirements and sampling; Decide conflicting requirements and Replace lot requirements (quality).
- Supplier result acceptance record.
