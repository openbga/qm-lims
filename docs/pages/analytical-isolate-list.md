---
title: Isolates
urls: analytical:isolate_list
views: analytical.isolate_views.isolate_list
templates: ops/list.html
models: analytical.Isolate, analytical.IsolateIdentification, analytical.AnalyticalTest, quality.Lot
reviewed: 2026-12-02
summary: Every microorganism picked from a count or a presence or absence test of a lot and what it was identified as. Filter by state, organism, cell form and lot state, or open an isolate.
---

## Common tasks

### Find an isolate

1. Type an isolate number such as LI-12, a lot number, a material, a test code, a genus, a genus and species or a word of the colony description in [[Search]].
2. Narrow the list with [[Status]], [[Identified to]], [[Cell form]] or [[Lot state]], then apply the filter.
3. Select the isolate number to open the isolate.

### See what holds a lot

1. Choose [[Awaiting identification]] in [[Status]] for isolates whose identification an analyst still has to record.
2. Choose [[Awaiting review]] for identifications a reviewer still has to sign.

### Open the lot or the test of an isolate

1. Select the lot number in the [[Lot]] column to open the lot's testing page, or the test in the [[Test]] column to open the test record.

## Good to know

- There is no button to add an isolate here. An analyst records it from the test record of a lot's count in CFU that shows colonies, or of a presence or absence test.
- A lot is released only once every isolate of its tests has a reviewed identification.
- A row shows the current identification. A later identification replaces the earlier one, which stays on the isolate's record.
- Isolates are never deleted. Isolates of rejected lots stay listed.
- Trends › Flora counts the isolates by organism across monitoring samples and lots' tests.

## Purpose

The register of isolates of the microbiological tests of lots, newest isolate first.

## Who can use it

- Sign-in required. Roles that can open it: analyst, reviewer, quality, admin and auditor. Others receive 403.
- The page has no action buttons.

## Layout

- **Section tabs**: Tests, QC batches, Investigations, Isolates (current).
- **Header**: title "Isolates" and an introduction: "Microorganisms picked from the counts and the presence or absence tests of lots and what each was identified as. A lot is released only once every isolate of its tests has a reviewed identification."
- **Filter**: Search, Status, Identified to, Cell form, Lot.
- **Table** columns: Isolate (LI-n link), Organism (with how far it was identified beneath), Lot (number link, with the material beneath, sortable), Test (test and code link, with the sample beneath), Recorded (sortable), Method, State. Test and Method give way first on narrow screens. **Columns** chooses which columns show.
- **Empty states**: "No records yet" ("An analyst records an isolate from a lot's count in CFU that shows colonies, or from a test for the presence or absence of a microorganism, on the test's page.") and "Nothing matches these filters" when a filter excludes everything.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Isolate number | Each row | Any reader | Opens the isolate |
| Lot number | Each row | Any reader | Opens the lot's testing page |
| Test | Each row | Any reader | Opens the test record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, max 100 | No | Matches the genus, the species, a genus and species together, the lot number, the material, the test code, the colony description, and the isolate number (LI-12 or 12) |
| Status | — | All, Awaiting identification, Awaiting review, Identified | No | Awaiting identification: no identification yet. Awaiting review: the current identification is not reviewed. Identified: it is reviewed |
| Identified to | `IsolateIdentification.level` | All, Species, Genus, Gram stain and cell form only, Not identified | No | Keeps isolates whose current identification is at that level |
| Cell form | `IsolateIdentification.form` | All, Cocci, Rods, Spore-forming rods, Yeast, Mould, Other | No | Keeps isolates whose current identification records that cell form |
| Lot state | `Lot.state` | All, Quarantine, Released, Rejected, Cancelled | No | Keeps isolates of lots in that state |
| Lot (address only) | `AnalyticalTest.lot` | Lot number | No | `?lot=` keeps one lot's isolates; there is no control for it |
| Test (address only) | `Isolate.test` | Test number | No | `?test=` keeps one test's isolates; there is no control for it |
| Isolate | `Isolate.pk` | LI-n | — | Identifier |
| Organism | `IsolateIdentification.organism` | "Genus species", "Genus sp.", Gram stain and cell form in words, "Not identified" or "Not identified yet" | — | The current identification, with how far it was identified beneath |
| Lot | `AnalyticalTest.lot` | Number, with the material beneath | — | The lot whose test the colony was picked from |
| Test | `Isolate.test` | Test label and code, with the sample beneath | — | The count or presence or absence test |
| Recorded | `Isolate.recorded_at` | Date and time | — | When the isolate was recorded |
| Method | `IsolateIdentification.method` | Method of the current identification | — | Empty before the first identification |
| State | — | Awaiting identification, Awaiting review, Identified | — | Where the isolate stands |

## Rules and hidden logic

- **Order and paging**: newest isolate first by default; sort by Isolate, Organism (genus, then species), Lot (number) or Recorded. Paged on the server.
- **Filters**: held in the address. An unknown filter value gives no filter. `?lot=` and `?test=` apply only when they are whole numbers.
- **Current identification**: the one no later identification replaces. State, Organism, Method, Identified to and Cell form use it.
- **Permissions**: reading is open to the five roles above. Admin status alone gives no action.

## Related pages

- Isolate record (each row)
- Test record; Lot testing
- [Testing: tests](/testing/)
- [Investigations](/testing/investigations/)
