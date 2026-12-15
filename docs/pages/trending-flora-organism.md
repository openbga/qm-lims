---
title: Isolates of an organism
urls: trending:flora_organism
views: trending.flora_views.flora_organism
templates: trending/flora.html
models: monitoring.Isolate, monitoring.Identification, analytical.Isolate, analytical.IsolateIdentification, monitoring.Point, monitoring.Limits, quality.Lot
reviewed: 2026-12-15
summary: Every isolate of one organism found in a period, in monitoring samples and in the tests of lots, their stability pulls and reassessments, newest first, with where it was found and how it was identified.
---

## Common tasks

### See every isolate of an organism

1. Select the organism's name in [[Flora]].
2. Read the table. Select an isolate number to open its record.

### Change the period

1. Change [[From]] or [[To]] and select [[Apply]].

### Go back to the flora

1. Select [[Flora]] in the breadcrumb. It keeps the period and filters you came with.

### Take the isolates away

1. Select [[Export filtered CSV]].

## Good to know

- The title is the organism's name, taken from the address. An address that names no organism gives 404.
- The period and filters come from Flora and stay in the address. The organism fixes Find and Identified to; Cell form still narrows a species or genus, as on Flora.
- The page lists the isolates whose current identification names this organism now, even if an earlier identification named another.
- The page only reads the record. Showing or exporting it writes no audit event.

## Purpose

Lists every isolate of one organism found in a period, so the isolates behind a count on Flora can be opened one by one.

## Who can use it

- Sign-in required. Roles that can open the page: analyst, reviewer, quality, admin and auditor. Other signed-in users receive 403.
- An address that names no organism gives 404.

## Layout

- **Breadcrumb**: Trends, Flora (with the same period and filters), the organism's name.
- **Header**: the organism's name and an introduction: how many isolates of monitoring samples and of lots' tests were found from the start to the end of the period, newest first.
- **Toolbar**: From, To, Found in, **More filters** (Area, Classification, Material, Cell form, Status), **Apply**, **Export filtered CSV** and **Columns**. There is no Find.
- **Table** columns: Isolate (link), Found, Found in (Monitoring sample, Lot test, Stability pull, Reassessment or Additional testing), Where (point with its area and classification, or lot with its material), Sample (monitoring sample with the count it was picked from, or the test with its sample, stability pull or reassessment), Identification (method or level, with the date and laboratory beneath), State. Sample and Identification give way first on narrow screens. **Columns** chooses which columns show.
- **Empty states**: "No isolate of this organism was found in this period" ("Choose a longer or earlier period, or go back to the flora.") and "No isolates match these filters" ("Clear the filters to see every isolate of this organism.").
- **Error state**: a filter that is not valid shows the error and no rows.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Isolate number | Each row | Any reader | Opens the isolate record |
| Point or lot, sample or test | Each row | Any reader | Opens that record |
| **Apply** | Always | Any reader | Shows the isolates for the period and filters |
| **Export filtered CSV** | Always | Any reader | Downloads the isolates as CSV. Nothing is exported when a filter is invalid |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| From, To | — | Date | No | The period, as on Flora |
| Found in | — | All, Monitoring samples, Lot tests | No | Limits the isolates to one source |
| Area, Classification | `Point.area`, `Limits.classification` | Choice | No | Monitoring isolates only |
| Material | `Lot.material` | Choice | No | Isolates of lots' tests only |
| Cell form | `Identification.form` | All, with the cell forms | No | Isolates whose current identification records that cell form |
| Status | `Identification.state` | All, Awaiting identification, Awaiting review, Identified | No | Where the isolates stand |
| Isolate | `Isolate.pk` | IS-n or LI-n | — | The isolate |
| Found | — | Date | — | The day the sample was taken or collected, the pull was pulled or the sample for reassessment or additional testing was taken, returned or withdrawn. Sortable |
| State | — | Awaiting identification, Awaiting review, Identified | — | Where the isolate stands |

## Rules and hidden logic

- **The organism**: the address names a species, a genus, a Gram stain and cell form, "Not identified" or "Not identified yet". It matches the current identification without regard to case.
- **Carried filters**: From, To, Found in, Area, Classification, Material, Cell form and Status come from the address, as does the period; the breadcrumb returns to Flora with them.
- **Period**: as on Flora, the twelve months ending today when none is given. "The period ends before it starts." and "Choose a period of at most 1,096 days." apply here too.
- **Filters**: an Area or Classification finds monitoring isolates only, a Material lot isolates only; both find nothing.
- **Lot tests**: release tests, stability pulls, reassessments and additional testing. The CSV found_in field identifies the source, including additional testing for AT-n.
- **Order and paging**: newest found first; Found sorts either way. Paged on the server.
- **Permissions and audit**: roles checked on the server. Nothing is written.
- **CSV columns**: isolate, found_on, found_in, point_or_lot, area_or_material, classification, sample, test, organism, identified_to, method, identified_on, contract_laboratory, report_reference, state.

## Related pages

- [Flora](/trends/flora/)
- Isolate record of a monitoring sample or of a lot's test (each row)
