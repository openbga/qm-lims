---
title: Record identification
urls: analytical:identification_record
views: analytical.isolate_views.identification_record
templates: catalog/form.html
models: analytical.IsolateIdentification, analytical.Isolate, laboratory.ContractLaboratory, core.AuditEvent
reviewed: 2026-12-15
summary: Record what an isolate picked from a test of a lot, stability pull or reassessment was identified as, by which method, when and where, or replace it with a reason. Analyst only. A reviewer who recorded neither signs its review.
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
- The earlier identification is kept, reviewed or not, and the new one is reviewed in its turn. The lot, pull or reassessment waits for that review.
- The day of the result cannot be before the day the material was sampled: the lot sample's collection, the pull's pulled-on day or the reassessment's sampled-on day.
- "Nothing was changed." refuses a replacement identical to the current one in every field, the day included.
- A released lot, a pull that is accepted or missed and a reassessment that is concluded or withdrawn take no identification. A rejected lot still does, for the investigation that follows.

## Purpose

Records the identification of an isolate of a test of a lot, a stability pull or a reassessment, or replaces the current one.

## Who can use it

- Sign-in required. **analyst** role only; others, including admin alone, receive 403. An unknown isolate gives 404.
- When the lot is released, or the pull or reassessment takes no more testing, you return to the isolate with the error (for a lot "Lot LOT is released: the isolates of its tests and their identifications no longer change."; for a pull for example "This pull is accepted; its tests take no more work.").

## Layout

- A form dialog (a plain page without JavaScript), titled "Record identification · LI-n" or, when one exists, "Replace identification · LI-n". Introduction when recording: "Record what the isolate was identified as, by which method and when. A reviewer who recorded neither the isolate nor this identification reviews it." When replacing: "The new identification replaces the current one, which is kept; a reviewer reviews it in its turn."
- **Record** panel: Isolate, Lot, Stability pull or Reassessment (with the sample), Picked from, Colony, and when replacing Current identification (organism and state).
- **Form sections**: Identification (Identified to, Genus, Species, Gram stain, Cell form), Method (Method, System and library, Score or match, Identified on), Where (Contract laboratory, Report reference), Note, and when replacing Change control (Why it replaces the earlier identification), with a hidden expected revision. The note "What you record is kept in the audit trail under your name." Buttons **Cancel** (to the isolate) and **Record identification** or **Replace identification**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record identification** / **Replace identification** | Always | Analyst | Records; message "LI-n identified as <organism>: awaiting review."; returns to the isolate |
| **Cancel** | Always | Analyst | Returns to the isolate |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Identified to | `IsolateIdentification.level` | The species, The genus only, Gram stain and cell form only, Not identified | Yes | How far the method identified it |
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

- On a test for an event after release, check the AT-n reference and its sample. Recording or replacing an identification advances that testing record's revision. The recorder cannot sign the comparison. The signed comparison closes the identification to further changes.

- **Prefill when replacing**: every field comes from the current identification, but Identified on is today.
- **Checks on saving** (under the account, test, lot and isolate locks): "Record changed. Reload and review before continuing." for a stale revision; the lot's, pull's or reassessment's refusal; "State why this identification replaces the earlier one." without a reason; "Nothing was changed." when a replacement equals the current identification in every field. The shared identification checks apply as for isolates of monitoring samples: "Choose what the isolate was identified to."; "Enter the genus."; "Enter the species."; "Leave the species empty unless the isolate was identified to species."; "Leave the genus empty unless the isolate was identified to genus."; "Record the cell form seen."; "Choose the method used."; "State why the isolate was not identified."; "Enter the day of the result."; "The day of the result cannot be in the future."; "The day of the result cannot be before the sample was taken." (the day the material was sampled); "Use letters only, for example Staphylococcus." and "Use letters only, for example epidermidis."
- **Effect**: one transaction stores the identification awaiting review at revision 1 with nothing frozen, raises the isolate's revision, raises the revision of a lot in Quarantine, of the pull or of the reassessment (so a disposition, acceptance or conclusion page opened earlier is refused as stale) and writes audit event `lot_isolate.identification_recorded` with the new identification, the replaced one and the reason. The recorder cannot sign the lot's QC disposition, accept the pull or conclude the reassessment.
- **Database guards**: an identification is never deleted and changes only once, when reviewed; it must fit its level; a replacement needs a reason and must replace an identification of the same isolate.

## Related pages

- Isolate record
- Review identification
- [Isolates](/testing/isolates/)
