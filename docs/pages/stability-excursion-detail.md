---
title: Storage excursion record
urls: stability:excursion_detail
views: stability.excursion_views.excursion_detail
templates: ops/record.html
models: stability.StorageExcursion, stability.StorageLocation, impact.Assessment, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-14
summary: One storage excursion: what the monitoring system showed, the lot samples, aliquots, reserve samples and stability studies held at the location during it, its impact assessments and its review. Quality concludes it.
---

## Common tasks

### Read what the excursion may have affected

1. Read [[Lot samples held]], [[Aliquots held]], [[Reserve samples held]] and [[Stability studies stored in the chamber]]. Select a record to open it.
2. While it awaits review the lists are read again each time the page opens; once concluded they are frozen.

### Record when it ended

1. Select [[Record end]]. It shows to analysts, reviewers and quality users while the excursion is Awaiting review and still going on.

### Assess the effect

1. Select [[Assess impact]]. Only quality users see it, and not while an assessment of this excursion is open.
2. Conclude the impact assessment, then conclude the excursion as assessed.

### Conclude or withdraw the excursion

1. Select [[Conclude]] once the end is recorded and no assessment of it is open. Sign with your PIN on that page.
2. If it was recorded in error, open [[More]] and select [[Withdraw]].

## Good to know

- While it awaits review the QC disposition of a lot whose sample or aliquot it held and the acceptance of a stability pull it affected are refused. Concluding or withdrawing lifts that.
- You cannot conclude or withdraw an excursion you recorded, or whose end you recorded, even with the quality role. The header says so.
- Concluding as no effect is refused when an impact assessment of the excursion was concluded; conclude as assessed. Assessed needs a concluded assessment.
- A concluded excursion shows the records as frozen with the conclusion and never changes. A withdrawn one stays on record and holds nothing back.

## Purpose

The record of one storage excursion with its evidence, the records found from the custody records, the impact assessments of it and the signed review of quality.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; others receive 403. An unknown excursion returns 404.
- **Record end**: Analyst, Reviewer, Quality. **Assess impact**, **Conclude** and **Withdraw**: Quality; the server checks again on each page.
- A quality person who recorded the excursion or its end sees the refusal "You recorded this excursion or its end. Another quality person reviews it." in place of **Conclude**, and no **Withdraw**.
- Admin alone is read-only here. A concluded or withdrawn excursion shows no actions.

## Layout

- **Header**: breadcrumbs (Storage excursions, EXC-n), title "<location code> · <what went outside> outside <storage condition>", status (Awaiting review, No effect, Effect assessed or Withdrawn), the muted line "Revision <n>" and the actions.
- **Notice** (while awaiting review): "Awaiting review" with "While it awaits review, the QC disposition of a lot whose sample or aliquot it held and the acceptance of a stability pull it affected are refused."
- **Details**: Location (code linking to the location, with its name), Storage condition, Began, Ended ("Still going on" until recorded), What went outside, Most extreme reading ("Not recorded" when none), What happened, Action taken ("None recorded"), Monitoring system, Evidence reference, Evidence link, Recorded by, Recorded; End recorded by and End recorded once the end was added; once decided Conclusion ("No effect on what was stored", "Effect assessed in an impact assessment" or "Withdrawn: recorded in error"), Reason and Decided.
- **Aliquots held** (Aliquot, Lot, At the location): shown live while awaiting review and in the frozen evidence once concluded; evidence frozen before aliquots were recorded has no such section. Empty state "No aliquot of a lot sample was held here during the excursion."
- **Lot samples held** (Sample, Lot, At the location) and **Reserve samples held** (Reserve, Lot, At the location): At the location gives the stay as "<from> to <until>", or "Since <from>" for a stay that had not ended, in the laboratory's time zone. Empty states "No lot sample was held here during the excursion." and "No reserve sample was held here during the excursion."
- **Stability studies stored in the chamber** (Study, Pulls affected), only for a location kept by registered equipment: empty state "No stability study was stored here during the excursion.", with the note "Found from the pulls recorded in the location's chamber: a study with no pull recorded there yet is not listed."
- After the conclusion each list carries the note "As frozen with the conclusion."; a withdrawn excursion shows none of them.
- **Impact assessments**: Assessment (IA-n and problem, linking to it), Status, Decided. Empty state: "No impact assessment of this excursion."
- **Signatures** and **History**: the signature of the review and the audit events of the excursion.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record end** | Awaiting review and the end is not recorded | Analyst, Reviewer, Quality | Opens Record end. The primary button for anyone who is not Quality |
| **Assess impact** | Awaiting review, you are Quality and no assessment of it is open | Quality | Opens the New impact assessment form with this excursion chosen |
| **Conclude** (primary) | Awaiting review, the end is recorded, no assessment of it is open, you recorded neither it nor its end | Quality | Opens the signing page |
| Muted note in place of Conclude | Awaiting review, you are Quality, and you recorded it or its end, or its end is not recorded or an assessment of it is open | Quality | No button. The note is "You recorded this excursion or its end. Another quality person reviews it.", "Record when the excursion ended first." or "IA-n of this excursion is still open: conclude or withdraw it." |
| **Withdraw** (under More, red) | Awaiting review, you recorded neither it nor its end, and no assessment of it that was not withdrawn exists | Quality | Opens the signing page |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Began / Ended | `StorageExcursion.started_at`, `.ended_at` | Date and time | — | The time outside the condition; the end is added once |
| What went outside / Most extreme reading | `.parameter`, `.extreme`, `.unit` | Text, decimal with unit | — | As the monitoring system showed |
| What happened / Action taken | `.description`, `.immediate_action` | Text | — | As recorded |
| Monitoring system / Evidence reference / Evidence link | `.monitoring_system`, `.monitoring_reference`, `.monitoring_url` | Text, link | — | Where the evidence is |
| Recorded by / End recorded by | `.recorded_by`, `.end_recorded_by` | Person | — | Who recorded it and its end; neither can review it |
| Conclusion / Reason / Decided | `.outcome`, `.decision_reason`, `.decided_at` | Choice, text, time | — | The signed review |
| Records held | `.evidence` | Frozen lists | — | Shown from the custody records while awaiting review; from the conclusion's frozen copy afterwards |
| Revision | `StorageExcursion.revision` | Integer | — | Raised by the end and by the review; signing pages bind to it |

## Rules and hidden logic

- **What is found**: a lot sample counts when a stay at the location, from receipt or the move that took it there until the next move or its disposal, overlaps the excursion; a sample rejected on receipt is left out. An aliquot counts the same way, from the time it was taken and where each move took it until it was used up or disposed of; one withdrawn as recorded in error is left out. A reserve sample counts the same way, from the start of the day it was retained; a reserve recorded with its place as text only counts from its first move into the register. For a location whose equipment is a stability chamber, the studies with pulls recorded in that chamber that were not closed before it began and had started by the day it ended, and their pulls of the same storage conditions that were not missed or accepted before it began and are held in the chamber, or had not been pulled before the day it began. Moves count from when they were recorded.
- **States**: Awaiting review, then Concluded or Withdrawn; both are final.
- **Review blocked until** the end is recorded and no impact assessment of the excursion is open. Concluding as assessed needs a concluded impact assessment of it; concluding as no effect is refused when one was concluded.
- **Gate**: while Awaiting review, a lot with a sample or aliquot it held cannot receive its QC disposition (the lot record lists "EXC-n at <code> awaits review: it held sample <ref>." or "... it held aliquot <identifier>."), and a pull in its chamber cannot be accepted ("EXC-n at <code> awaits review: the pull was stored in its chamber.").
- **Signatures and audit**: events `excursion.recorded`, `excursion.ended`, `signed.excursion_reviewed` and `signed.withdrawn`.
- **Immutable**: what was recorded is never edited; a concluded or withdrawn excursion cannot change.

## Related pages

- [Storage excursions](/stability/excursions/)
- Storage location record (link from the location)
- Record end; Conclude; Withdraw; New impact assessment (from the actions)
- Sample record, Aliquot record, Reserve sample record, Study record, Lot record (links from the held records)
- Impact assessment record (from Impact assessments)
