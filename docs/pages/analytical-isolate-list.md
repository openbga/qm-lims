---
title: Isolates
urls: analytical:isolate_list
views: analytical.isolate_views.isolate_list
templates: ops/list.html
models: analytical.Isolate, analytical.IsolateIdentification, analytical.AnalyticalTest, quality.Lot
reviewed: 2026-12-10
summary: Every microorganism picked from a count or a presence or absence test of a lot, a stability pull or a reassessment, and what it was identified as. Filter by state, organism, cell form, source and lot state.
---

## Common tasks

### Find an isolate

1. Type an isolate number (LI-12), a lot, study, pull (STB-001-P3) or reassessment (RA-2), a material, a test code, a genus and species or a word of the colony in [[Search]].
2. Narrow the list with [[Status]], [[Identified to]], [[Cell form]], [[Tested for]] or [[Lot state]], then apply the filter.
3. Select the isolate number to open the isolate.

### See what holds a lot, a pull or a reassessment

1. Choose [[Awaiting identification]] in [[Status]] for isolates whose identification an analyst still has to record.
2. Choose [[Awaiting review]] for identifications a reviewer still has to sign.

### Open the lot or the test of an isolate

1. Select the lot number in the [[Lot]] column to open the lot's testing page, or the test in the [[Test]] column to open the test record.

## Good to know

- There is no button to add an isolate here. An analyst records it from the test record of a count in CFU that shows colonies, or of a presence or absence test.
- A lot is released, a pull accepted and a reassessment concluded only once every isolate of its tests has a reviewed identification.
- A row shows the current identification. A later identification replaces the earlier one, which stays on the isolate's record.
- Isolates are never deleted. [[Tested for]] separates isolates of lot testing, stability pulls and reassessments. The Lot column names the lot of a pull's study or of a reassessment too.
- Trends › Flora counts the isolates by organism across monitoring samples and lots' tests.

## Purpose

The register of isolates of the microbiological tests of lots, stability pulls and reassessments, newest isolate first.

## Who can use it

- Sign-in required. Roles that can open it: analyst, reviewer, quality, admin and auditor. Others receive 403.
- The page has no action buttons.

## Layout

- **Section tabs**: Tests, QC batches, Investigations, Isolates (current).
- **Header**: title "Isolates" and an introduction: "Microorganisms picked from the counts and the presence or absence tests of lots, stability pulls and reassessments, and what each was identified as. A lot is released, a pull accepted and a reassessment concluded only once every isolate of its tests has a reviewed identification."
- **Filter**: Search, Status, Identified to, Cell form, Tested for, Lot state.
- **Table** columns: Isolate (LI-n link), Organism (with how far it was identified beneath), Lot (number link, with the material beneath, sortable; the lot of the pull's study or of the reassessment too), Test (test and code link, with the sample, or the stability pull or reassessment, beneath), Recorded (sortable), Method, State. Test and Method give way first on narrow screens. **Columns** chooses which columns show.
- **Empty states**: "No records yet" ("An analyst records an isolate from a count in CFU that shows colonies, or from a test for the presence or absence of a microorganism, on the test's page.") and "Nothing matches these filters" when a filter excludes everything.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Isolate number | Each row | Any reader | Opens the isolate |
| Lot number | Each row | Any reader | Opens the lot's testing page |
| Test | Each row | Any reader | Opens the test record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, max 100 | No | Matches the genus, the species, a genus and species together, the lot number (also of a pull's study or a reassessment), the material, the study identifier of a pull, a pull such as STB-001-P3, a reassessment such as RA-2 or its sample reference, the test code, the colony description, and the isolate number (LI-12 or 12) |
| Status | — | All, Awaiting identification, Awaiting review, Awaiting my review, Identified | No | Awaiting identification: no identification yet. Awaiting review: the current identification is not reviewed. Awaiting my review: it is not reviewed and you recorded neither the isolate nor that identification (reviewer role only; others see no rows). Identified: it is reviewed |
| Identified to | `IsolateIdentification.level` | All, Species, Genus, Gram stain and cell form only, Not identified | No | Keeps isolates whose current identification is at that level |
| Cell form | `IsolateIdentification.form` | All, Cocci, Rods, Spore-forming rods, Yeast, Mould, Other | No | Keeps isolates whose current identification records that cell form |
| Tested for | — | All, Lot testing, Stability pulls, Reassessments | No | Keeps isolates picked from the tests of lots, of stability pulls or of reassessments |
| Lot state | `Lot.state` | All, Quarantine, Released, Rejected, Cancelled | No | Keeps isolates whose lot is in that state: the lot tested, the lot of the pull's study or the lot reassessed |
| Lot (address only) | `AnalyticalTest.lot` | Lot number | No | `?lot=` keeps one lot's isolates; there is no control for it |
| Test (address only) | `Isolate.test` | Test number | No | `?test=` keeps one test's isolates; there is no control for it |
| Isolate | `Isolate.pk` | LI-n | — | Identifier |
| Organism | `IsolateIdentification.organism` | "Genus species", "Genus sp.", Gram stain and cell form in words, "Not identified" or "Not identified yet" | — | The current identification, with how far it was identified beneath |
| Lot | `AnalyticalTest.lot` | Number, with the material beneath | — | The lot whose test the colony was picked from; for a pull or a reassessment, the lot of its study or of the lot reassessed |
| Test | `Isolate.test` | Test label and code, with the sample, "Stability pull STUDY-Pn" or "Reassessment RA-n, sample …" beneath | — | The count or presence or absence test |
| Recorded | `Isolate.recorded_at` | Date and time | — | When the isolate was recorded |
| Method | `IsolateIdentification.method` | Method of the current identification | — | Empty before the first identification |
| State | — | Awaiting identification, Awaiting review, Identified | — | Where the isolate stands |

## Rules and hidden logic

- **Order and paging**: newest isolate first by default; sort by Isolate, Organism (genus, then species), Lot (number, over all three kinds) or Recorded. Paged on the server.
- **Filters**: held in the address. An unknown filter value gives no filter. `?lot=` and `?test=` apply only when they are whole numbers.
- **Current identification**: the one no later identification replaces. State, Organism, Method, Identified to and Cell form use it.
- **Permissions**: reading is open to the five roles above. Admin status alone gives no action.
- **Awaiting my review** (Status `mine`) keeps isolates of tests whose current identification awaits review where you recorded neither the isolate nor that identification. Only holders of the reviewer role get rows; anyone else sees none. The reviewer dashboard counts the same rows.

## Related pages

- Isolate record (each row)
- Test record; Lot testing
- [Testing: tests](/testing/)
- [Investigations](/testing/investigations/)
