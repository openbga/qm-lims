---
title: Sign review
urls: analytical:test_review
views: analytical.views.test_review
templates: analytical/sign.html, analytical/_summary.html
models: analytical.AnalyticalTest, analytical.InstrumentReading, quality.Lot, laboratory.ContractApproval, core.ElectronicSignature, core.PINCredential
reviewed: 2026-12-15
summary: Independently review one submitted test and sign it with your PIN as reviewed. Out-of-specification results are reviewed too; the investigation decides their validity.
---

## Common tasks
### Sign the review
1. Check results against the raw data. Check [[Assay result A]] against a contract mass report, or the Test B revision in [[Acceptance]] for large units.
2. Enter your [[Signing username]], [[Signature PIN]] and a [[Reason]].
3. Select [[Sign and review]].
### Set or change your signature PIN
1. Select [[Enroll or change your signature PIN]] if you have no PIN yet.
## Good to know
- You cannot review a test whose data you recorded, corrected, submitted or attached, whose sample use you recorded or withdrew, or whose batch QC you recorded, even as a reviewer.
- If the method version asks for qualified reviewers, you also need a current qualification to review it. One to perform it does not count.
- If the test changes after you open this page, the signature is refused and you must review again. Five wrong PINs in a row lock your PIN for 15 minutes.
- A test that started after its sample's holding time is refused here until quality accepts the late start.
- Every reagent or standard lot the result rests on is checked again. A lot rejected since holds the review until a concluded impact assessment of that lot decides the test.

## Purpose

Independently review one submitted test and sign it with meaning **reviewed**. Out-of-specification results can also be reviewed; the investigation decides their validity.

## Who can use it

- Sign-in required. **Reviewers** only; others receive 403.
- Never a user who generated the test's data (observation recorders including superseded ones, whoever recorded that testing started, whoever recorded or corrected a contract laboratory result, the submitter, recorders of the batch's QC, whoever recorded or withdrew a quantity of sample used), even with the reviewer role.
- Requires an enrolled signature PIN.
- **Admin** alone, or a superuser without a lab role, receives 403 when opening the page or posting it; admin is not a scientific role. Admin together with the required role may act, subject to the same independence rules.

## Layout

- Breadcrumbs and a card "Sign review · T-n": the sentence "Your signature records reviewed for T-n at record revision N", a summary (test, lot and sample, Specification as code and version with its hash, Sample used (the uses that stand, such as "250 mg of S-1-A1; 1.2 g of S-1" or, for a stability or reassessment test, "250 mg of STB-001 · Long-term 100 days", or "Not recorded"), Acceptance, Replicates as recorded separated by "; " with the unit, or for qualitative tests each outcome followed by what was observed in brackets, Assay result A for mass variation (the assay test, code, value and unit frozen with the result), Reported by contract laboratory ("code · name · report NUMBER dated DATE", plus the reported A, unit and test number for mass variation) when a contract laboratory reported the result, followed by Approval revoked when the approval it relied on was revoked since, Mean when there is one, Reportable with unit and " · conforms" or " · OUT OF SPECIFICATION"; Imported, when replicates were imported from an instrument export: "replicate N from FILE row R" for each, then " · read again from the stored file: agrees" or " · DOES NOT AGREE WITH THE STORED FILE:" with the reasons; Instrument readings, when a reading was taken for the test: "replicate N NAME VALUE UNIT from ASSET" for each reading the current replicates record (or "none recorded in the current replicates"), then "N readings not recorded:" with each, then " · read again: agrees" or " · DOES NOT AGREE WITH WHAT THE DEVICE SENT:" with the reasons), signer, the link **Enroll or change your signature PIN**, the form, **Cancel** and **Sign and review**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and review** | Always | Reviewer | Test becomes Reviewed; "Signed review recorded for T-n."; returns to the test |
| **Cancel** | Always | Reviewer | Nothing signed |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Acceptance (summary) | `AnalyticalTest.requirement` | Text | — | The frozen criterion and, when applicable, the table name and stages. For large-unit Test B the two groups of three form a single six-unit first stage. |
| Signing username | — | Text | Yes | Must equal your own username |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature |
| Reason | `AuditEvent.reason` | Text, max 2000 | Yes | Review comment |
| Expected revision (hidden) | `AnalyticalTest.revision` | Integer | Yes | Revision when the page opened |

## Rules and hidden logic

- For additional testing, check the test on the AT-n record against its release specification. Your review advances the testing revision and excludes you from signing the comparison, even if you also hold the quality role.

- Check each numbered sample unit against its original record and the plan. With three outcomes, Acceptable means that between one and c units exceeded m and none exceeded M. With two outcomes the same set is Satisfactory. Both pass.

- If the page says **Inspection held**, review the submitted result against its original plan. Your signature leaves the hold in place. Quality must reconcile the lot separately before release.

- **Checked before the PIN form opens** (on opening and on submitting, with the same rules the signature uses): an impossible review never shows a PIN field, so no PIN is checked and no failed attempt is counted. Redirects to the test record with the first applicable warning: "Lot LOT-TEST-001 is no longer in quarantine." (for a stability test the pull's reason: it must be pulled and not yet accepted and its study active); "This test is not awaiting review."; "You cannot review your own test." (you recorded, corrected or submitted its data, including a contract laboratory result, or recorded its batch QC, even if you also hold the reviewer role); for a test judged in stages, a refusal while another time point of the same dosage units has fewer units recorded or goes on to a later stage (for example "T-8 dissolution_8h, tested on the same dosage units, goes on to 12 units. The stages apply to every time point of the same units together: record the units of this test up to 12."; return the test so they are recorded); then, for a test that started after its sample's holding time and whose late start quality has not accepted, "Testing started N after the sample's holding time of T ended (start by …, started …). A quality person accepts the late start before the result is reviewed. To repeat the test instead, a reviewer returns it and quality records that it cannot be completed." (for a result out of specification: "…; the investigation then decides whether the result is valid."); "Batch QC no longer passes; this test cannot be reviewed."; then the lot messages below. Signing rechecks everything under lock, including the revision.
- **Qualified reviewer**: when the test's frozen method version was approved with Reviewers qualified for the method, you need an approved qualification to review that method (activity = the method code, case ignored, Qualified for "Reviewing results"), in effect now. Otherwise the review is refused with "No approved, current qualification to review “<code>”." The check repeats when you sign, with those qualifications locked. The qualification relied on is recorded on the test with the review and shown on the test record as Reviewer's qualification. A method version that does not ask for it checks nothing beyond the reviewer role.
- **Preconditions**: test Submitted ("This test is not awaiting review."); not your own ("You cannot review your own test."); the lot's rule set version approved (not checked for a stability test: a pull is under no rule set, its criteria are the protocol's frozen on the test; "An approved rule revision is required."; it need not be in force still, so a result is reviewed and an investigation proceeds after a later version retired it); lot in quarantine (or, for a stability test, the pull open for testing); batch still Open with QC passed ("Batch QC no longer passes; this test cannot be reviewed."); calculation unchanged: the reportable value, the reportable text frozen at submission (for example "<10" or "Absent") and conformance are recalculated from the current replicates and must match ("Calculated result changed; return the test for resubmission."); every imported replicate still agrees with its stored file, read again with the frozen file import ("An imported replicate no longer agrees with the file it was read from; return the test for correction."). Every instrument reading a current replicate records still agrees with it, read again with the format of the connection it was taken through ("An instrument reading no longer agrees with what the device sent; return the test for correction.").
- **Lots the result rests on**: the lots recorded with the current replicates, with the plates a count was read from and with the batch's current QC are checked again for the day each was used, and the review is refused (on opening and on signing, with those lots locked so a rejection waits for it) when:
  - a lot was not fit for use that day: "Lot X was not fit for use on DAY, when it was used for this result: REASONS Return the test: the replicates are corrected with a lot fit for use.";
  - a lot, or a lot a solution was prepared from, was rejected since and no concluded assessment of it has decided the test: "This result was recorded with lot X, rejected since. It is reviewed once a concluded impact assessment of X decides whether it was affected.";
  - a conforming result was found affected by the latest concluded assessment: "IA-n, the impact assessment of lot X, found this result affected. Return the test: the replicates are corrected with a lot fit for use, or quality records that the test cannot be completed."
  When the PIN was correct and the review is refused for a lot, the refusal is audited as `test.review_refused` on the test (the lots found, and the refusal message as the reason) although nothing is signed.
  A failing (out-of-specification) result found affected can still be reviewed, so its investigation decides it. Nothing is said when the configuration does not recheck lots.
- **Instrument readings**: the summary lists the values read from connected balances and meters and the readings no replicate records (taken again, for example). They are kept as evidence; review them against the replicates. They do not block the review.
- **Mass variation** uses the assay frozen at submission. Check each reported mass and confirm that the report identifies the same assay as the summary. Matching numbers alone do not identify a test. A conforming result cannot be reviewed if the assay no longer counts. Return the result for correction. A failing result still goes through review and investigation.
- **Result reported by a contract laboratory**: the summary names the laboratory and its report; check the replicates against that report, which also holds the laboratory's batch QC, instruments and calculation inputs. The test has no QC batch of this laboratory, so the batch check does not apply. The reported values have no stored inputs and are not recalculated from inputs; the reportable result and conformance are still worked out again from the replicates and must match.
- **Approval revoked**: when the approval the result relied on was revoked since, the summary shows "The approval this result relied on (CLA-n) was revoked on DATE TIME. The result stands as recorded. The approval's record lists every result that relied on it, for quality to assess under the laboratory's procedure." It is information only.
- **Not enforced by this page**: a revoked contract laboratory approval does not block the review.
- **Stale page**: "Record changed. Reload and review before signing."
- **Identity and session**: "Enter your own signing username and PIN." (audited `signature.identity_denied`); "Session expired. Sign in again before signing."
- **PIN**: "Enroll a signature PIN first."; "Signature PIN was not accepted."; five consecutive failures lock the PIN for 15 minutes ("Signature PIN is temporarily locked."). Failures are audited (`signature.denied`) even though the signing is rejected.
- **Effect**: in one transaction the test becomes Reviewed, test revision and the revision of the lot (or, for a stability test, the pull) rise by 1, `signed.reviewed` is audited and an immutable signature (signer, meaning, server time, revision, content hash) is stored.
- Review does not release the lot; disposition is a separate signed decision. Reviewing a stability test never changes the lot: the pull's acceptance is a separate signed decision (see Accept pull).

## Related pages

- Test record (return target).
- Accept the late start of a test: where quality accepts a start after the holding time.
- [Signature PIN](/signature-pin/)
