---
title: Specification version
urls: catalog:specification_revision
views: catalog.views.specification_revision
templates: catalog/specification_revision.html
models: catalog.SpecificationRevision, catalog.SpecificationTest, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-15
summary: One version of a specification: its facts, tests and acceptance criteria, signatures and history. Quality users build the draft here and send it for independent approval.
---

## Common tasks
### Add a test to the draft
1. Select [[Add test]]. It shows only to quality users while the version is a draft.
### Remove a test from the draft
1. Select [[Remove]] on the test's row, then give a reason on that page. It shows only to quality users on a draft.
### Approve the version
1. Select [[Review and approve]]. It shows only if you did not create or change this draft.
2. Check the content and sign with your PIN on that page.
### Withdraw the draft
1. Select [[Withdraw draft]], then give a reason on that page.
### Open the method of a test
1. In [[Tests and acceptance criteria]], select the method code.
## Good to know
- If you created or changed this draft, [[Independent approval]] shows and another quality user must sign it.
- Tests cannot be edited. To change one, remove it and add it again.
- Approval needs at least one test, and each method needs an approved version that applies when this version takes effect.
- An approved version shows [[Frozen]]: it and its tests cannot be changed. Create a new version from the specification record.
- Lots keep the version frozen when their requirements were assigned.

## Purpose

One version of a specification: its facts, the tests and acceptance criteria, signatures and history. Quality users build the draft here and send it for independent approval.

## Who can use it

- Sign-in required. Viewing requires one of **analyst**, **reviewer**, **quality**, **admin** or **auditor**; others receive 403 Forbidden.
- **admin** without a laboratory role can view everything here but sees no create, edit, approval or signing controls. An administrator who also holds the lab role an action needs gets that action, under the same independence rules.
- **Add test**, **Withdraw draft**, test **Remove**: **quality** role, drafts only.
- **Review and approve**: quality role, draft, and only if you did not author or edit it.
- Controls are shown from the role and state only; the server rechecks every action.

## Layout

- **Breadcrumbs**: Specifications and methods, specification code, "Version N". Under the heading: status, "Record revision N" and the specification title.
- **Alerts**: "Independent approval" ("You authored or edited this draft, so another quality approver must sign it.") for quality users on a draft they cannot approve; "Frozen" for approved versions ("This approved version and its tests cannot be changed. Content hash" and the full hash).
- **Version facts**: Material, Stage and scope, Effective, Basis, Author, Reason for version.
- **Tests and acceptance criteria**: table with #, Test (code and name), Method (link), Acceptance criterion, Rounding, Replication, Required, and **Remove** for draft editors. Empty state "No tests yet" ("Approval requires at least one test with an approved method.") with an **Add test** button for quality.
- **Signatures**: one line per signature: "Signed", the signer, the meaning, the time, "Record revision N" and the start of the content hash; "Not signed." when none.
- **History**: attributed audit events for this version only (not the specification's), oldest first, or the empty state "No recorded history".
- **Foot line**: the version identifier, when the page was viewed and by whom.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Add test** | Draft | Quality | Opens the Add test form |
| **Withdraw draft** | Draft | Quality | Opens the Withdraw page |
| **Review and approve** | Draft, you are independent of its author and editors, and no later version is already approved for the same dates (otherwise the header says why) | Quality | Opens the Approve page |
| **Remove** (on a test row) | Draft | Quality | Opens the Remove test form |
| Method link | Always | Any viewer | Opens that method |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Status | `SpecificationRevision.status` | Draft, Approved, Withdrawn | — | Only Approved versions are used for lots. |
| Record revision | `SpecificationRevision.revision` | Integer | — | Increases on every test change, approval and withdrawal; signatures bind to it. |
| Effective | `SpecificationRevision.effective_from`, `effective_until`, `superseded_from`, `superseded_by` | Date and time range | — | End exclusive. When a later version retired it, a second line reads "Superseded by version N from <time>", or "Superseded by version N before it took effect" when it never applied. |
| Basis | `SpecificationRevision.basis` | Text | — | Basis of the limits. |
| Reason for version | `SpecificationRevision.change_reason` | Text | — | Reason given when the version was created. |
| # | `SpecificationTest.position` | Integer | — | Display order. |
| Test | `SpecificationTest.code`, `name` | Text | — | Test code and name. |
| Acceptance criterion | limits, or `expected_result` and `expected_text` | Decimal range with unit, or outcome and criterion | — | Numeric and count: "98 – 102 %" when both bounds are inclusive; otherwise each bound with its symbol, e.g. "> 5 and ≤ 10 mg/g", "< 10 CFU/g", "≤ 200 CFU/g". Qualitative: outcome and criterion, e.g. "Absent: Not detected in 25 g"; a line approved before outcomes were recorded shows the criterion alone. A numeric line that states its measurement uncertainty adds the rule after the limits, e.g. "; guarded acceptance, U = 0.8 % (k = 2), guard band w = 1.5 U = 1.2 %: accepted from 96.2 to 103.8 %", "; non-binary statement, U = 0.8 % (k = 2), guard band w = U = 0.8 %: pass from 95.8 to 104.2 %; conditional pass up to the limits, conditional fail up to 0.8 % beyond them, fail further out" or "; simple acceptance, U = 0.8 % (k = 2)", and "U evaluated in" the record named for it below the result type. The result type ("Numeric with limits", "Count (whole number)", "Qualitative (expected outcome)") is shown below. A test judged in stages reads, for example, "Quantity Q = 80 % (acceptance table in stages)", with each stage below it: "Stage 1: 6 units: each unit ≥ 85 %", "Stage 2: 6 more units: mean of 12 units ≥ 80 %; no unit < 65 %" and so on; content uniformity reads "Content uniformity: acceptance value L1 = 15.0, L2 = 25.0, T = 100.0 % of label claim (acceptance table in stages)" with "Stage 1: 10 units: acceptance value of 10 units ≤ 15.0 (k = 2.4)" and "Stage 2: 20 more units: acceptance value of 30 units ≤ 15.0 (k = 2.0); no unit below 0.75 M or above 1.25 M"; disintegration reads "Conforms: Disintegrates within 15 minutes in water at 37 °C · Disintegration: 6 units, then 12 more (acceptance table in stages)" with "Stage 1: 6 units: each unit conforms" and "Stage 2: 12 more units: at least 16 of 18 units conform". A large-unit line names "Large-unit disintegration (Test B, PDG Q-02 Rev 2)" and shows "6 units in two groups of 3" for stage 1. Both groups contribute to the same decision. A count judged by a sampling plan reads its samples with their accept and reject numbers, for example "Double sampling: 50 units, accept 0, reject 3; then 50 more, accept 3, reject 4 (sampling by attributes)", with each sample below it: "Sample 1: 50 units: accept with at most 0 nonconforming units in the 50 units inspected, reject with 3 or more" and so on. |
| Rounding | `SpecificationTest.reporting_decimals` | Integer | — | "N decimals" or "Exact"; "Not applicable" for qualitative tests. |
| Replication | `replicates`, `replicate_limits`, `max_retests`, `stages` | Integers | — | "N replicates", ", each within limits" when more than one and enforced, then "up to N retests" or "no retests". A test judged in stages reads "6 units, more in stages" ("10 units, more in stages" for content uniformity and mass variation; "1 count for each sample" for a sampling plan). |
| Required | `SpecificationTest.required`, `per_container` | Yes/No | — | "Required", "Required for each sampled container" or "Information only". |

## Rules and hidden logic

- For a sample-unit line the table gives n, c, the applicable limits and the number of outcomes. Replication shows how many units the analyst records on that test.

- For inspection by lot size the acceptance criterion shows the procedure, level, what is counted and every approved or draft band with normal, tightened and reduced sample sizes and thresholds. Each count applies to one sample. The second decision uses both counts.

- **Required for each sampled container** means every sampled container needs its own result. Check the sampling plan for the count. Keep a lot-size inspection on a separate line because it covers the whole lot. On a draft, remove the line and add it again to change this setting.
- **Draft only changes**: tests can be added or removed only while the version is Draft. Approved and withdrawn versions and their tests are immutable at the database level.
- **Revision**: each test added or removed increases the record revision by 1.
- **Mass variation line** (checked at signing, not on this page): the line's table names an assay line, which must be a test of the same version, numeric in the same unit and judged on its replicates, and required whenever the mass-variation line is: "Test CU: its assay result A comes from assay, which is not a test of this version." / "… which must be numeric in % of label claim and judged on its replicates, not in stages." / "it is required for QC disposition, so its assay line assay must be required too." A method whose calculation gives the masses must calculate in the mass unit: "… calculates in g; the masses of this mass variation are weighed in mg."
- **Approval prerequisites** (checked at signing, not on this page): at least one test; a test whose method has a calculation in the version that applies when the specification will (its start, or now if that has passed) is numeric with the calculation's unit; every test passes the Add test shape rules, and every qualitative test has an expected outcome (remove and re-add a copied line that has none); every test's method has an approved method version that applies at that moment; no later-numbered approved version of this specification overlaps it. An earlier approved version it overlaps is retired by the approval (see Approve specification version).
- **Independence**: the author, or anyone who made another change to the draft (any audit event on it other than a signature), cannot approve it. Quality users in that position see the "Independent approval" alert instead of the approve button.
- **Approval**: signature meaning "approved", binds the record revision, stores a content hash (see the Approve page).
- **Withdrawn** versions show Withdrawn and no action buttons.
- Audit actions are listed as stored, for example `specification_revision.test_added`.

## Related pages

- Specification (record page).
- [Methods](/catalog/methods/)
- Add test, Remove test, Approve specification, Withdraw draft.
- Sampling lot page: links here from frozen requirements.
