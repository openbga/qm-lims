---
title: Isolate record
urls: monitoring:isolate_detail
views: monitoring.isolate_views.isolate_detail
templates: ops/record.html
models: monitoring.Isolate, monitoring.Identification, monitoring.Sample, monitoring.Investigation, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-14
summary: One isolate of a monitoring sample: what it was identified as, where it was picked from, its identifications with their review, signatures and history. Analysts record the identification; a reviewer signs its review.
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

- The Organism fact shows the current identification, even before it is reviewed. The State shows whether it is reviewed.
- A reviewer who recorded the isolate or the identification cannot review it. The page shows the reason in place of the button.
- An earlier identification replaced before its review shows "Replaced before review". Nothing is deleted.
- An investigation covering the sample is not concluded until the isolate has a reviewed identification.

## Purpose

Shows one isolate with its identifications and leads to recording, replacing and reviewing an identification.

## Who can use it

- Sign-in required. Viewing: analyst, reviewer, quality, admin or auditor; others receive 403. An unknown isolate gives 404.
- **Record identification** and **Replace identification** show to the analyst role; **Review identification** to the reviewer role. The server checks the role again on each page.

## Layout

- **Header**: "Isolate IS-n · MS-n", the state (Awaiting identification, Awaiting review, Identified), the identifier, "Revision N" and the action buttons.
- **Notice**: "Awaiting identification" (amber; "Record what the isolate was identified as once the result is in.") or "Awaiting review" (amber; "A reviewer who recorded neither the isolate nor this identification reviews it."). None once the current identification is reviewed.
- **Details**: Organism (with how far it was identified beneath), Same organism (see Rules), Sample (link, with the time taken), Point (link, with its name), Area, Classification, Picked from (the count, with its current reading beneath), Colony, Recorded by, Recorded, and Investigation (the investigations covering the sample's excursions or trend alerts, or with a trend alert that counted the sample; a link when there is one).
- **Identifications** (the latest first, with the note "The latest first. A later identification replaces the one before it; the earlier one is kept."): Organism (with, for a replacement, "Replaces the earlier identification: <reason>" beneath), Identified to (with the Gram stain and cell form beneath when also recorded), Method (with the system and score beneath), Where ("In house", or the contract laboratory code with the report reference), Identified on, Recorded by, Review (Reviewed, Awaiting review or Replaced before review). Method, Where and Recorded by give way first on narrow screens. Empty: "No identification yet."
- **Signatures** and **History**: the review signatures and the audit events of the isolate and its identifications.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record identification** | No identification yet | Analyst | Opens the Record identification form; primary button |
| **Replace identification** | An identification exists | Analyst | Opens the Replace identification form; under More when the current one is reviewed |
| **Review identification** | The current identification awaits review and you recorded neither the isolate nor it | Reviewer | Opens the signed review page; primary button |
| The reason "You recorded this isolate or its identification; another reviewer reviews it." | Awaiting review, reviewer, review refused | Reviewer | Shown in place of the review button |
| Sample, Point, Investigation links | Where shown | Any viewer | Open that record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Organism | `Identification.organism` | "Genus species", "Genus sp.", Gram stain and cell form in words, "Not identified" or "Not identified yet" | — | The current identification |
| Sample, Point, Area | `Isolate.sample` | MS-n, code, text | — | Where and when the sample was taken |
| Classification | `Limits.classification` | Text | — | The classification of the limits version frozen on the sample |
| Picked from | `Isolate.line` | Parameter, with the current reading | — | The count the colony was picked from |
| Colony | `Isolate.colony` | Text | — | What the colony looked like |
| Recorded by, Recorded | `Isolate.recorded_by`, `recorded_at` | Person, date and time | — | Who recorded the isolate and when |
| Revision | `Isolate.revision` | Integer | — | Rises with each identification recorded |
| Identified to | `Identification.level` | Species, Genus, Gram stain and cell form only, Not identified | — | How far it was identified |
| Method | `Identification.method` | Choice, with system and score beneath | — | How it was identified |
| Where | `contract_laboratory`, `report_reference` | "In house" or laboratory code | — | Who identified it |
| Identified on | `Identification.identified_on` | Date | — | The day of the result |
| Review | `Identification.state` | Reviewed, Awaiting review, Replaced before review | — | Whether the identification is signed |

## Rules and hidden logic

- **State shown**: Awaiting identification until the first identification is recorded; Awaiting review while the current one is unsigned; Identified once it is reviewed.
- **Current identification**: the one no later identification replaces. Each replacement links to the one it replaces; the earlier ones stay as recorded.
- **Who cannot review**: whoever recorded the isolate or that identification, even with the reviewer role. Whoever recorded an identification can still record a later one; a different reviewer reviews it.
- **Same organism**: shown only when the current identification names a species, genus, or Gram stain and cell form. It counts the other isolates of that organism found in the twelve months ending today, in monitoring samples and in lots' tests, and links to the organism's page on Flora with the default period. It reads "No other isolate in the last 12 months" when there is none.
- **Immutability**: an isolate and its identifications are never deleted; an identification changes only once, when it is reviewed.

## Related pages

- [Isolates](/monitoring/isolates/)
- Monitoring sample record
- Record identification, Review identification
- Excursion investigation record (covering the sample)
