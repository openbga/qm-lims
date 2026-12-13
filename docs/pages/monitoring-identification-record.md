---
title: Record identification
urls: monitoring:identification_record
views: monitoring.isolate_views.identification_record
templates: catalog/form.html
models: monitoring.Identification, monitoring.Isolate, laboratory.ContractLaboratory, core.AuditEvent
reviewed: 2026-12-13
summary: Record what an isolate was identified as, by which method, when and where, or replace the current identification with a reason. Analyst only. A reviewer who recorded neither signs its review.
---

## Common tasks

### Record the identification

1. Choose what it was [[Identified to]] and enter the genus and species it needs.
2. Choose the [[Method]] and the day under [[Identified on]]. Add the [[Contract laboratory]] and [[Report reference]] when a laboratory identified it.
3. Select [[Record identification]].

### Replace the identification

1. Check the fields filled in from the current identification and change what differs.
2. Enter [[Why it replaces the earlier identification]] and select [[Replace identification]].

### Record that it could not be identified

1. Choose [[Not identified]] under [[Identified to]], and state why in [[Note]].
2. Select [[Record identification]].

## Good to know

- The choice in [[Identified to]] controls which fields show a required asterisk. The field help gives the conditions.

- The earlier identification is kept, reviewed or not, and the new one is reviewed in its turn.
- Genus and species are tidied: the genus starts with a capital, the species is lower case, letters only.
- "Nothing was changed." refuses a replacement identical to the current one in every field, the day included.
- You cannot review an isolate or identification you recorded, even with the reviewer role.

## Purpose

Records the identification of an isolate, or replaces the current one.

## Who can use it

- Sign-in required. **analyst** role only; others, including admin alone, receive 403. An unknown isolate gives 404.

## Layout

- A form dialog (a plain page without JavaScript), titled "Record identification · IS-n" or, when one exists, "Replace identification · IS-n". Introduction when recording: "Record what the isolate was identified as, by which method and when. A reviewer who recorded neither the isolate nor this identification reviews it." When replacing: "The new identification replaces the current one, which is kept; a reviewer reviews it in its turn."
- **Record** panel: Isolate, Sample (with its point), Picked from, Colony, and when replacing Current identification (organism and state).
- **Form sections**: Identification (Identified to, Genus, Species, Gram stain, Cell form), Method (Method, System and library, Score or match, Identified on), Where (Contract laboratory, Report reference), Note, and when replacing Change control (Why it replaces the earlier identification), with a hidden expected revision. The note "What you record is kept in the audit trail under your name." Buttons **Cancel** (to the isolate) and **Record identification** or **Replace identification**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record identification** / **Replace identification** | Always | Analyst | Records; message "IS-n identified as <organism>: awaiting review."; returns to the isolate |
| **Cancel** | Always | Analyst | Returns to the isolate |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Identified to | `Identification.level` | The species, The genus only, Gram stain and cell form only, Not identified | Yes | How far the method identified it |
| Genus | `genus` | Text, max 80 | At species and genus | For example Staphylococcus |
| Species | `species` | Text, max 80 | At species | The epithet, for example epidermidis; empty at genus level |
| Gram stain | `gram` | Not stained, Gram-positive, Gram-negative, Gram-variable | No | The stain result, when done |
| Cell form | `form` | Not recorded, Cocci, Rods, Spore-forming rods, Yeast, Mould, Other | At Gram stain and cell form only | The cell form seen |
| Method | `method` | None, MALDI-TOF mass spectrometry, Biochemical or phenotypic panel, Gene sequencing (such as 16S rRNA or ITS), Gram stain and microscopy, Other (described in the note) | Unless not identified | How it was identified |
| System and library | `system` | Text, max 160 | No | Instrument or kit and the library version matched against |
| Score or match | `confidence` | Text, max 80 | No | The score or match the method reports, as reported |
| Identified on | `identified_on` | Date | Yes | The day the result was obtained; today when recording |
| Contract laboratory | `contract_laboratory` | Choice of contract laboratories (code · name) | No | Empty when identified in house |
| Report reference | `report_reference` | Text, max 120 | No | The laboratory's report or sample number |
| Note | `note` | Text | Only when not identified | Anything the reviewer needs; why it was not identified |
| Why it replaces the earlier identification | `reason` | Text | When replacing | Stored with the replacement and in the audit event |
| Expected revision (hidden) | `Isolate.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Prefill when replacing**: every field comes from the current identification, but Identified on is today.
- **Checks on saving** (under the isolate's lock; a stale revision, a missing reason, the level and the letters of the genus and species are checked first, one at a time, and the other problems found are then shown together): "Record changed. Reload before saving." for a stale revision; "State why this identification replaces the earlier one." without a reason; "Choose what the isolate was identified to."; "Enter the genus." (species or genus); "Enter the species." (species); "Leave the species empty unless the isolate was identified to species."; "Leave the genus empty unless the isolate was identified to genus." (Gram stain and cell form only, or not identified); "Record the cell form seen." (Gram stain and cell form only); "Choose the method used." (any level but not identified); "State why the isolate was not identified." (not identified, without a note); "Enter the day of the result."; "The day of the result cannot be in the future."; "The day of the result cannot be before the sample was taken."; "Use letters only, for example Staphylococcus." and "Use letters only, for example epidermidis."; "Nothing was changed." when a replacement equals the current identification in every field.
- **Effect**: one transaction stores the identification awaiting review at revision 1 with nothing frozen, raises the isolate's revision and writes audit event `monitoring_isolate.identification_recorded` with the new identification, the replaced one and the reason.
- **Database guards**: an identification is never deleted and changes only once, when reviewed; it must fit its level; a replacement needs a reason and must replace an identification of the same isolate.

## Related pages

- Isolate record
- Review identification
- [Isolates](/monitoring/isolates/)
