---
title: Excursion investigation record
urls: monitoring:investigation_detail
views: monitoring.views.investigation_detail
templates: ops/record.html
models: monitoring.Investigation, monitoring.Covered, monitoring.CoveredTrend, monitoring.Reading, monitoring.Isolate, monitoring.Identification, impact.Assessment, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-14
summary: One excursion investigation: the excursions and trend alerts it covers, the findings, the impact assessment, the conclusion and outcome, signature and history. Quality records findings, adds excursions or alerts and concludes it.
---

## Common tasks

### Record what was found

1. Select [[Record findings]]. It shows to quality while the investigation is open.
2. Fill in the laboratory check, the cause, the products and lots affected and the actions; save as often as needed.

### Conclude the investigation

1. Read [[Investigation open]] for what is still missing.
2. Select [[Conclude investigation]]. It shows to a quality person who recorded none of the findings or the covered samples' data, once nothing is missing.
3. Choose the outcome and sign with your PIN on that page.

### Cover more excursions or alerts

1. Select [[Add excursions or alerts]] to add further ones while the investigation is open.

### Assess the impact on lots

1. Open the [[More]] menu and select [[Assess impact]] to start an impact assessment; then name it in the findings.

## Good to know

- Whoever recorded findings, or data of a covered sample, cannot conclude it. The page shows the reason in place of the conclude button.
- Every isolate of a covered sample needs a reviewed identification before the investigation is concluded.
- Every covered sample must be reviewed, the samples a trend alert counted included, and a named impact assessment concluded, before the investigation is.
- Concluding freezes the excursions, the trend alerts, the isolates with their identification, the findings and the conclusion. A concluded investigation never changes.
- A Confirmed outcome needs actions recorded. Not confirmed does not. Nothing here holds or releases a lot.

## Purpose

Shows one investigation with everything that defines it and leads to recording findings, adding excursions or alerts and concluding.

## Who can use it

- Sign-in required. Viewing: analyst, reviewer, quality, admin or auditor; others receive 403.
- **Record findings**, **Add excursions or alerts**, **Assess impact** and **Conclude investigation** show to the quality role only, while the investigation is open. Concluding also needs independence (see rules).

## Layout

- **Header**: "Excursion investigation EI-n", the state (Open, Confirmed, Not confirmed), the identifier, "Revision N" and the action buttons.
- **Notice**, open investigations only: "Investigation open" with what is still missing, or "The findings are recorded. A quality person who recorded none of them, and none of the samples' data, concludes the investigation."
- **Details**: when concluded Outcome and Conclusion; then Laboratory and sampling check, Microorganisms identified, Cause, Products and lots affected, Actions, Quality-system reference, Impact assessment (link, with its state), Opened by, Opened, and Concluded when it is.
- **Excursions covered**: Sample, Point, Parameter, Reading, Limits, Taken, Excursion. Empty: "No excursion."
- **Trend alerts covered**: Sample, Point, Parameter, Reading, Taken, Rules broken, Samples counted, with a note that it shows what each rule found when the alert was added. Empty: "No trend alert."
- **Isolates**: Isolate (IS-n link), Sample, Point, Picked from, Organism, State, for every isolate of the samples covered, the samples each covered trend alert counted included. While the investigation is open each shows its current identification, with the note "The isolates of the samples covered, each with its current identification." Once concluded the section shows what the signed conclusion froze, with the note "The isolates as the signed conclusion froze them; an isolate recorded or identified again since is marked.": the organism frozen, State "Reviewed when concluded", "Identified again since: <organism>" beneath when a later identification replaced it, and an isolate recorded after the conclusion with its current identification and State "Recorded after the conclusion". Point and Picked from give way first on narrow screens. Empty: "No isolate recorded on the samples covered."
- **Signatures** and **History**: the conclusion signature and the audit events.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record findings** | Open | Quality | Opens the Record findings form |
| **Add excursions or alerts** | Open | Quality | Opens the Add excursions or alerts form |
| **Assess impact** (under More) | Open | Quality | Opens the New impact assessment page |
| **Conclude investigation** | Open, you recorded no findings and no data of a covered sample, nothing missing | Quality | Opens the signed conclusion page; primary button |
| The reason "You recorded findings of this investigation, or data of a sample it covers; another quality person concludes it." | Open, quality, you are an author | Quality | Shown in place of the conclude button |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Outcome | `Investigation.outcome` | Confirmed, Not confirmed | — | Shown when concluded |
| Conclusion | `conclusion` | Text | — | Shown when concluded |
| Laboratory and sampling check | `laboratory_check` | Text | — | Whether sampling, handling, incubation, media or the count explains the result |
| Microorganisms identified | `identification` | Text | — | What the identification of the isolates shows, where the excursion is microbial. The isolates recorded on the samples are listed in the Isolates section |
| Cause | `cause` | Text | — | The root cause found, or that none was found |
| Products and lots affected | `effect` | Text | — | Which products and lots were made or exposed, and what was decided about them |
| Actions | `actions` | Text | — | Corrective and preventive actions |
| Quality-system reference | `quality_reference` | Text | — | The deviation, investigation or CAPA record |
| Impact assessment | `impact_assessment` | Link with state | — | The assessment of the lots affected |
| Opened by, Opened, Concluded | `opened_by`, `opened_at`, `concluded_at` | Person, date and time | — | Who and when |
| Revision | `revision` | Integer | — | Rises with each change |

## Rules and hidden logic

- **What is missing** (the notice, and the page that signs): the laboratory check, the cause and the products and lots affected are recorded; every covered sample is reviewed, the samples each covered trend alert counted included ("Review the samples first: MS-n."); every isolate of a covered sample has a reviewed current identification ("Record and review the identification of the isolates first: IS-n, IS-m."); a named impact assessment is concluded, not open or withdrawn. Actions are checked for the Confirmed outcome when you sign.
- **Who cannot conclude**: whoever recorded findings (read from the audit trail), or took, logged, recorded readings of or corrected a reading of a covered sample, recorded an isolate of it or an identification of one, the samples each covered trend alert counted included. Opening the investigation or adding excursions or alerts is not authorship.
- **Immutability**: once concluded, the findings, the conclusion and the covered excursions and trend alerts never change; the database refuses changing or deleting them.

## Related pages

- [Excursion investigations](/monitoring/investigations/)
- Record findings, Add excursions or alerts, Conclude investigation
- Isolate record (each isolate)
- Monitoring sample record (each covered excursion or alert)
- Impact assessment (named in the findings)
