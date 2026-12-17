---
title: Cleaning verification
urls: cleaning:verification_detail
views: cleaning.views.verification_detail
templates: ops/record.html
models: cleaning.Verification, cleaning.Sample, cleaning.Location, analytical.AnalyticalTest, analytical.Investigation
reviewed: 2026-12-16
summary: One cleaning verification: its samples by location, their tests and results, investigations, the visual inspection and the conclusion.
---

## Common tasks

### Log the samples

1. Select [[Log sample]] once for each location. Each sample's tests are assigned at once.

### Record the visual inspection

1. Select [[Record visual inspection]].

### Record and review results

1. Open a test in [[Tests]] and record, submit and review it there.

### Conclude

1. Select [[Conclude]] (quality, once no work is in progress).

### Clean again after a failure

1. Select [[Clean again]] on a verification that did not meet the plan.

## Good to know

- A result above its limit opens an investigation on its test; the verification cannot be concluded while it is open.
- Concluding needs a quality person who did none of the work, not even reviewing a result.
- Met the plan needs every location sampled within the clean hold time, every result conforming and the visual inspection passed.
- The conclusion does not release the equipment; that stays in the site's systems.

## Purpose

Shows a cleaning verification and leads to its work.

## Who can use it

- Sign-in required. Roles that can open the page: analyst, reviewer, quality, admin and auditor. Others receive 403.
- **Log sample**, **Record visual inspection** and **Clean again**: analyst. **Conclude**: quality.

## Layout

- **Header**: title "Cleaning verification · CV-N", state, revision and actions.
- **Notice** while open: "Does not meet the plan" or "Not yet decided" with the reasons.
- **Details**: Plan, Production equipment, Cleaning record, Product removed, Batch removed, Cleaning ended, Clean hold time, Cleaning again after, Followed by, Visual inspection, What was seen, Investigation reference, Started by, Conclusion, Concluded.
- **Samples**: Location, Technique, Sample (opens its label), Taken, Taken by, Outcome.
- **Tests**: Test, Residue, Limit, Result, State. Empty: "No sample is logged yet: each sample's tests are assigned when it is logged."
- **Investigations** (when any): Investigation, Trigger, State.
- **Signatures** and **History**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Log sample** | Open, a location not sampled | Analyst | Opens Log sample |
| **Record visual inspection** | Open, not recorded | Analyst | Opens Record visual inspection |
| **Conclude** | Open, nothing in progress, you did none of the work | Quality | Opens the conclusion signature |
| Refusal note | Quality who cannot conclude | Quality | The independence reason, or "Conclude once no work is in progress." |
| **Clean again** | Did not meet the plan and not yet followed | Analyst | Opens Start verification with this one chosen |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Outcome | — (from the tests) | Conforms, Fails, Pending | — | Of the location's residues |
| Result | `AnalyticalTest.reportable_text` | Text, e.g. <0.5 | — | As submitted |
| Visual inspection | `Verification.visual` | Passed, Failed, Not recorded | — | Recorded once |

## Rules and hidden logic

- **Not met**: a result above its limit, a failed visual inspection or a sample taken after the clean hold time.
- **Pending**: a location not sampled, a result not reviewed, an open investigation, or no visual inspection.
- **Revision**: every change of a test's evidence advances the verification's revision.

## Related pages

- [Cleaning verifications](/cleaning/verifications/)
- Cleaning plan
- Log sample
- Record visual inspection
- Conclude verification
- Test (Testing)
- Investigation (Testing)
