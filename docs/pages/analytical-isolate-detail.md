---
title: Isolate record
urls: analytical:isolate_detail
views: analytical.isolate_views.isolate_detail
templates: ops/record.html
models: analytical.Isolate, analytical.IsolateIdentification, analytical.AnalyticalTest, quality.Lot, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-15
summary: One isolate picked from a test of a lot, stability pull or reassessment: what it was identified as, where it came from, its identifications with their review, signatures and history. Analysts identify it; a reviewer signs.
---

## Common tasks

### Record the identification

1. Select [[Record identification]]. It shows to analysts while the isolate has no identification.
2. Fill in the form that opens. A reviewer then reviews it.

### Replace an identification

1. Select [[Replace identification]] when a new method, laboratory result or correction gives a different answer. After a reviewed identification it is under [[More]].
2. Give the reason on the form. The earlier identification stays.

### Review the identification

1. Check the identification in the [[Identifications]] table.
2. Select [[Review identification]] and sign with your PIN on the page that opens. It shows to reviewers while the current identification awaits review.

## Good to know

- The lot is not released, the pull not accepted and the reassessment not concluded until every isolate of its tests has a reviewed identification.
- A reviewer who recorded the isolate or the identification cannot review it. The page shows the reason in place of the button.
- Once the lot is released, the pull accepted or missed or the reassessment concluded or withdrawn, the isolate no longer changes. A rejected lot still takes identifications.
- An earlier identification replaced before its review shows "Replaced before review". Nothing is deleted.

## Purpose

Shows one isolate of a test of a lot, a stability pull or a reassessment with its identifications and leads to recording, replacing and reviewing an identification.

## Who can use it

- Sign-in required. Viewing: analyst, reviewer, quality, admin or auditor; others receive 403. An unknown isolate gives 404.
- **Record identification** and **Replace identification** show to the analyst role; **Review identification** to the reviewer role. The server checks the role again on each page.

## Layout

- **Header**: "Isolate LI-n · " and the lot number, the pull identifier (STUDY-Pn) or the reassessment (RA-n) or additional testing (AT-n) label, the state (Awaiting identification, Awaiting review, Identified), the identifier, "Revision N" and the action buttons. Breadcrumbs (Testing, Isolates, LI-n).
- **Notice**: "Lot released", "Pull accepted", "Reassessment concluded" or "Additional testing concluded" (info; it was decided with this isolate as identified here and its isolates no longer change), "No longer changes" (info; a missed pull, a closed study or a withdrawn reassessment, with the reason), else "Awaiting identification" (amber; "Record what the isolate was identified as once the result is in, then a reviewer reviews it.") or "Awaiting review" (amber; "A reviewer who recorded neither the isolate nor this identification reviews it."), each followed by "The lot is not released until then.", "The pull is not accepted until then." or "The reassessment is not concluded until then." while that decision is still to take (a lot in quarantine, a pulled pull of an active study, an open reassessment). None once the current identification is reviewed and nothing is decided.
- **Details**: Organism (with how far it was identified beneath), Same organism (see Rules), Lot (a lot's tests: link to the lot's testing page, with the material) or Stability pull or Reassessment (link, with the lot and material beneath), Sample (a lot sample's reference with the time collected; for a pull "Time point …" with "Pulled <date>"; for a reassessment its sample with "Sampled <date>"), Picked from (the test, as a link, with its replicates as recorded, its reportable result once evaluated, or "No result yet"), Acceptance, Colony, Recorded by, Recorded.
- **Identifications** (the latest first, with the note "The latest first. A later identification replaces the one before it; the earlier one is kept."): Organism (with, for a replacement, "Replaces the earlier identification: <reason>" beneath), Identified to, Method (with the system and score beneath), Where ("In house", or the contract laboratory code with the report reference), Identified on, Recorded by, Review (Reviewed, Awaiting review or Replaced before review). Method, Where and Recorded by give way first on narrow screens. Empty: "No identification yet."
- **Signatures** and **History**: the review signatures and the audit events of the isolate and its identifications.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record identification** | No identification yet and the isolate still changes (see Rules) | Analyst | Opens the Record identification form; primary button |
| **Replace identification** | An identification exists and the isolate still changes | Analyst | Opens the Replace identification form; under More when the current one is reviewed |
| **Review identification** | The current identification awaits review, the isolate still changes, and you recorded neither the isolate nor it | Reviewer | Opens the signed review page; primary button |
| The reason "You recorded this isolate or its identification; another reviewer reviews it." | Awaiting review, reviewer, review refused | Reviewer | Shown in place of the review button |
| The reason "Lot LOT is released: the isolates of its tests and their identifications no longer change." or the pull's or reassessment's reason (for example "This pull is accepted; its tests take no more work.") | Decision taken or testing ended | Analyst, reviewer | Shown in place of every button |
| Lot, test links | Each | Any viewer | Open that record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Organism | `IsolateIdentification.organism` | "Genus species", "Genus sp.", Gram stain and cell form in words, "Not identified" or "Not identified yet" | — | The current identification |
| Lot, Stability pull, Reassessment, Additional testing, Sample | `AnalyticalTest.lot`, `pull`, `reassessment`, `sample` | Number with material; pull or reassessment with its lot; reference with time or date | — | Where the colony comes from |
| Picked from | `Isolate.test` | Test label, name and code | — | The count or presence or absence test the colony was picked from |
| Acceptance | `AnalyticalTest.spec` | Text | — | The test's frozen acceptance criterion |
| Colony | `Isolate.colony` | Text | — | What the colony looked like |
| Recorded by, Recorded | `Isolate.recorded_by`, `recorded_at` | Person, date and time | — | Who recorded the isolate and when |
| Revision | `Isolate.revision` | Integer | — | Rises with each identification recorded |
| Identified to | `IsolateIdentification.level` | Species, Genus, Gram stain and cell form only, Not identified | — | How far it was identified |
| Method | `IsolateIdentification.method` | Choice, with system and score beneath | — | How it was identified |
| Where | `contract_laboratory`, `report_reference` | "In house" or laboratory code | — | Who identified it |
| Identified on | `IsolateIdentification.identified_on` | Date | — | The day of the result |
| Review | `IsolateIdentification.state` | Reviewed, Awaiting review, Replaced before review | — | Whether the identification is signed |

## Rules and hidden logic

- If the test belongs to additional testing, the AT-n link opens the record for the event. Any outstanding identification or review blocks the comparison. Its signature closes this isolate to changes.

- **State shown**: Awaiting identification until the first identification is recorded; Awaiting review while the current one is unsigned; Identified once it is reviewed.
- **Current identification**: the one no later identification replaces. Each replacement links to the one it replaces; the earlier ones stay as recorded.
- **Who cannot review**: whoever recorded the isolate or that identification, even with the reviewer role. Whoever recorded an identification can still record a later one; a different reviewer reviews it.
- **Effect on the decision**: the lot cannot be released, the pull accepted or recorded as missed, its study closed, nor the reassessment concluded or withdrawn while an isolate of its tests has no reviewed current identification. Whoever recorded an isolate or an identification cannot sign the lot's QC disposition, accept the pull or conclude the reassessment.
- **When it changes**: a lot in Quarantine or Rejected takes identifications and reviews; a Released lot takes none (a cancelled lot has no tests). A pull's tests take them only while the pull is pulled, awaiting acceptance, in an active study; a reassessment's only while it is open. Each change raises the pull's or reassessment's revision.
- **Same organism**: shown only when the current identification names a species, genus, or Gram stain and cell form. It counts the other isolates of that organism found in the twelve months ending today, in monitoring samples and in lots' tests, and links to the organism's page on Flora with the default period. It reads "No other isolate in the last 12 months" when there is none.
- **Immutability**: an isolate and its identifications are never deleted; an identification changes only once, when it is reviewed.

## Related pages

- [Isolates](/testing/isolates/)
- Test record; Lot testing
- Record identification, Review identification
