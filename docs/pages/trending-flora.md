---
title: Flora
urls: trending:flora
views: trending.flora_views.flora_summary
templates: trending/flora.html
models: monitoring.Isolate, monitoring.Identification, analytical.Isolate, analytical.IsolateIdentification, monitoring.Point, monitoring.Limits, quality.Lot
reviewed: 2026-12-03
summary: The microorganisms found in a period, in monitoring samples and in the tests of lots, their stability pulls and reassessments, counted by what each isolate's current identification names. Compare with the period before and see what is new.
---

## Common tasks

### See the flora of a period

1. Open [[Flora]] under Trends. The period already shows the twelve months ending today.
2. Change [[From]] or [[To]] and select [[Apply]].
3. Read [[Isolates]] and [[Previous period]] for each organism.

### Find an organism

1. Type a genus or species in [[Find]], for example a genus, or a genus and a species.
2. Select the organism to open every isolate of it.

### See what is new

1. Sort by [[First found]], or look for [[New in this period]] beside the date.

### Narrow to an area or a material

1. Select [[More filters]].
2. Choose an [[Area]], [[Classification]] or [[Material]], then select [[Apply]].

### Take the table away

1. Apply the filters you want.
2. Select [[Export filtered CSV]].

## Good to know

- An area or classification finds isolates of monitoring samples only, and a material finds isolates of lots' tests only. Choosing both finds nothing.
- Isolates are grouped by the current identification, without regard to case. An isolate with no identification yet is listed as "Not identified yet".
- An isolate is found on the day its monitoring sample was taken, its lot sample collected, its stability pull pulled or its reassessment sampled, not the day it was identified.
- Find looks at genus and species only and leaves out isolates awaiting identification.
- The page only reads the record. It does not judge an organism, and showing or exporting it writes no audit event.

## Purpose

Counts the isolates of monitoring samples and of lots' tests by organism for a period and the period before it. It helps see which flora is found and which organism is new. It is derived from the record each time; nothing is stored.

## Who can use it

- Sign-in required. Roles that can open the page: analyst, reviewer, quality, admin and auditor. Other signed-in users receive 403.
- The page has no action that changes a record. **Export filtered CSV** shows to the same roles.

## Layout

- **Section tabs**: Charts, Evaluations, Flora (current) and Product review. Product review shows only to quality, auditor and admin.
- **Header**: title "Flora" and an introduction giving the period, the number of isolates and organisms, how many were first found in the period and how many days Previous period counts.
- **Toolbar**: Find (search), From, To, Found in, **More filters** (Area, Classification, Material, Identified to, Cell form, Status), **Apply**, **Export filtered CSV** and **Columns**. A note under it explains the days and the filters.
- **Table** columns: Organism (name link, with how far it was identified beneath), Isolates, Previous period, First found (with "New in this period" when it applies), Last found, Areas, Materials, Monitoring, Lot tests, Gram stain and cell form, Awaiting review. Last found, Monitoring, Lot tests, Gram stain and cell form and Awaiting review give way first on narrow screens; Areas and Materials next. **Columns** chooses which columns show.
- **Empty states**: "No isolate was found in this period" ("Isolates appear here once an analyst records them from a monitoring sample or a test of a lot, a stability pull or a reassessment. Choose a longer or earlier period.") and "No organisms match these filters" ("Search covers the genus and species of the current identifications.").
- **Error state**: a filter that is not valid shows the error and no rows.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Organism name | Each row | Any reader | Opens the organism's isolates with the same period and filters |
| **Apply** | Always | Any reader | Shows the flora for the period and filters; they stay in the address |
| **Export filtered CSV** | Always | Any reader | Downloads the organisms of the filters as CSV, in the sort order chosen. Nothing is exported when a filter is invalid |
| **Columns** | Always | Any reader | Chooses the columns shown, kept per user |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Find | `Identification.genus`, `species` | Text, max 100 | No | Matches part of the genus or species. Two words match a genus and a species exactly. Leaves out isolates awaiting identification |
| From | — | Date | No | First day of the period |
| To | — | Date | No | Last day of the period, included |
| Found in | — | All, Monitoring samples, Lot tests | No | Limits the isolates to one source |
| Area | `Point.area` | Choice, "Any area" | No | Monitoring isolates of samples taken in that area |
| Classification | `Limits.classification` | Choice, "Any classification" | No | Monitoring isolates of samples whose limits have that classification |
| Material | `Lot.material` | Choice, "Any material" | No | Isolates of tests of lots of that material |
| Identified to | `Identification.level` | All, Species, Genus, Gram stain and cell form only, Not identified | No | Keeps isolates whose current identification is at that level |
| Cell form | `Identification.form` | All, with the cell forms | No | Keeps isolates whose current identification records that cell form |
| Status | `Identification.state` | All, Awaiting identification, Awaiting review, Identified | No | Where the isolates stand |
| Organism | `Identification.organism` | "Genus species", "Genus sp.", Gram stain and cell form in words, "Not identified" or "Not identified yet" | — | The current identification; beneath, how far it was identified, or "Awaiting identification" |
| Isolates | — | Count | — | Isolates of the organism found in the period |
| Previous period | — | Count | — | Isolates found in the same number of days just before From, under the same filters |
| First found | — | Date | — | The earliest isolate of the organism under the same filters at any time up to To |
| Last found | — | Date | — | The latest isolate found in the period |
| Areas | `Point.area` | Text | — | Areas, with the classification, of the monitoring isolates in the period |
| Materials | `Lot.material` | Text | — | Materials of the lot isolates in the period |
| Monitoring, Lot tests | — | Count | — | The isolates by source |
| Gram stain and cell form | `Identification.gram`, `form` | Text | — | What species and genus identifications also record; empty for other rows |
| Awaiting review | `Identification.state` | Count | — | Isolates in the period whose current identification is not yet reviewed |

## Rules and hidden logic

- **Period**: with neither date, the twelve months ending today. From alone runs a year from it, at most to today. To alone ends a year's period. Dates are local days in the deployment time zone; a date must be from 1900-01-01 to 2999-12-31. With neither date the fields show the twelve months used; the introduction always states the period.
- **Period limits**: "The period ends before it starts." when To is before From; "Choose a period of at most 1,096 days." when it is longer.
- **Found on**: the day the monitoring sample was taken, the lot's sample was collected, the stability pull was pulled or the reassessment's sample was taken.
- **Lot tests**: the tests of a lot's release testing, of its stability pulls and of its reassessments; a material filter covers all three.
- **Organism**: the current identification, the one no later identification replaces. Only species, genus ("Genus sp."), and Gram stain and cell form are named. "Not identified" is an identification saying it was not identified; "Not identified yet" is an isolate with no identification. Names group without regard to case.
- **Previous period**: the same number of days just before From, with the same filters.
- **First found and new**: the earliest isolate under the same filters. "New in this period" shows when it falls in the period, and only for rows naming a species, genus, or Gram stain and cell form.
- **Filters**: Find, Identified to and Cell form leave out isolates awaiting identification; so does a Status other than Awaiting identification. A Status of Awaiting identification shows only those.
- **Order and paging**: most isolates first, then by name. Organism, Isolates, Previous period, First found and Last found sort. Paged on the server. An organism found only before the period is not listed.
- **Permissions**: roles are checked on the server for every request.
- **Audit**: showing the page writes nothing; the CSV export is not audited either.
- **CSV columns**: organism, identified_to, isolates, monitoring_isolates, lot_test_isolates, previous_period, first_found, first_found_in_period, last_found, areas, materials, gram_stain_and_cell_form, awaiting_review, period_from, period_to.

## Related pages

- [Charts](/trends/)
- [Evaluations](/trends/evaluations/)
- [Product review](/trends/product-review/)
- Flora of one organism (each organism name)
- [Isolates of monitoring samples](/monitoring/isolates/)
- [Isolates of lots' tests](/testing/isolates/)
