---
title: Isolates
urls: monitoring:isolate_list
views: monitoring.isolate_views.isolate_list
templates: ops/list.html
models: monitoring.Isolate, monitoring.Identification, monitoring.Sample, monitoring.Point
reviewed: 2026-12-10
summary: Every microorganism picked from the plate of a monitoring sample and what it was identified as. Filter by state, organism, cell form, area and period to see the flora found, or open an isolate.
---

## Common tasks

### Find an isolate

1. Type an isolate number such as IS-12, a genus, a genus and species, a point code, an area or a word of the colony description in [[Search]].
2. Narrow the list with [[Status]], [[Identified to]], [[Cell form]], [[Area]] or [[Taken]], then apply the filter.
3. Select the isolate number to open the isolate.

### See what needs work

1. Choose [[Awaiting identification]] in [[Status]] for isolates whose identification an analyst still has to record.
2. Choose [[Awaiting review]] for identifications a reviewer still has to sign.

### See the flora of an area

1. Choose an [[Area]] and a period in [[Taken]].
2. Sort by [[Organism]] to group the same organisms together.

## Good to know

- There is no button to add an isolate here. An analyst records it from a sample whose count in CFU shows growth.
- A row shows the current identification. A later identification replaces the earlier one, which stays on the isolate's record.
- [[Identified]] means the current identification is reviewed. Filters on organism level and cell form look at the current identification only.
- Isolates are never deleted.
- Trends › Flora counts the isolates by organism across monitoring samples and lots' tests.

## Purpose

The register of isolates of monitoring samples, newest isolate first.

## Who can use it

- Sign-in required. Roles that can open it: analyst, reviewer, quality, admin and auditor. Others receive 403.
- The page has no action buttons.

## Layout

- **Section tabs**: Points, Routes, Schedules, Samples, Isolates (current), Excursions, Trend alerts and Investigations.
- **Header**: title "Isolates" and an introduction: "Microorganisms picked from the plates of monitoring samples and what each was identified as. Filter by area, period, organism or cell form to see the flora found."
- **Filter**: Search, Status, Identified to, Cell form, Area, Taken.
- **Table** columns: Isolate (IS-n link), Organism (with how far it was identified beneath), Point (code link with the area beneath, sortable), Sample (MS-n link), Taken (sortable), Picked from, Method, State. Sample, Picked from and Method give way first on narrow screens. **Columns** chooses which columns show.
- **Empty states**: "No records yet" ("An analyst records an isolate from a monitoring sample whose count shows growth.") and "Nothing matches these filters" when a filter excludes everything.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Isolate number | Each row | Any reader | Opens the isolate |
| Point code | Each row | Any reader | Opens the point |
| Sample number | Each row | Any reader | Opens the sample |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Search | — | Text, max 100 | No | Matches the genus, the species, a genus and species together, the point code and area, the colony description, and the isolate number (IS-12 or 12) |
| Status | — | All, Awaiting identification, Awaiting review, Awaiting my review, Identified | No | Awaiting identification: no identification yet. Awaiting review: the current identification is not reviewed. Awaiting my review: it is not reviewed and you recorded neither the isolate nor that identification (reviewer role only; others see no rows). Identified: it is reviewed |
| Identified to | `Identification.level` | All, Species, Genus, Gram stain and cell form only, Not identified | No | Keeps isolates whose current identification is at that level |
| Cell form | `Identification.form` | All, Cocci, Rods, Spore-forming rods, Yeast, Mould, Other | No | Keeps isolates whose current identification records that cell form |
| Area | `Point.area` | All, each area of the points | No | Keeps isolates of samples taken in that area |
| Taken | `Sample.taken_at` | All, In the last 3 months, In the last 12 months, In the last 2 years | No | Keeps isolates of samples taken within that period |
| Sample (address only) | `Isolate.sample` | Sample number | No | `?sample=` keeps one sample's isolates; there is no control for it |
| Point (address only) | `Sample.point` | Point number | No | `?point=` keeps one point's isolates; there is no control for it |
| Isolate | `Isolate.pk` | IS-n | — | Identifier |
| Organism | `Identification.organism` | "Genus species", "Genus sp.", Gram stain and cell form in words, "Not identified" or "Not identified yet" | — | The current identification, with how far it was identified (Species, Genus, Gram stain and cell form only, Not identified) beneath |
| Point | `Sample.point` | Code, with the area beneath | — | Where the sample was taken |
| Sample | `Isolate.sample` | MS-n | — | The sample the colony was picked from |
| Taken | `Sample.taken_at` | Date and time | — | When the sample was taken |
| Picked from | `Isolate.line` | Parameter name | — | The count in CFU the colony was picked from |
| Method | `Identification.method` | Method of the current identification | — | Empty before the first identification |
| State | — | Awaiting identification, Awaiting review, Identified | — | Where the isolate stands |

## Rules and hidden logic

- **Order and paging**: newest isolate first by default; sort by Isolate, Organism (genus, then species; isolates not identified last), Point (then taken) or Taken. Paged on the server.
- **Filters**: held in the address. An unknown filter value gives no filter. `?sample=` and `?point=` apply only when they are whole numbers.
- **Current identification**: the one no later identification replaces. State, Organism, Method and the filters use it.
- **Permissions**: reading is open to the five roles above. Admin status alone gives no action.
- **Awaiting my review** (Status `mine`) keeps isolates whose current identification awaits review where you recorded neither the isolate nor that identification. Only holders of the reviewer role get rows; anyone else sees none. The reviewer dashboard counts the same rows.

## Related pages

- Isolate record (each row)
- Monitoring sample record
- [Monitoring samples](/monitoring/samples/)
- [Excursions](/monitoring/excursions/)
