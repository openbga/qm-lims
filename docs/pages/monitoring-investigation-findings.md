---
title: Record investigation findings
urls: monitoring:investigation_findings
views: monitoring.views.investigation_findings
templates: catalog/form.html
models: monitoring.Investigation, impact.Assessment, core.AuditEvent
reviewed: 2026-12-02
summary: Record or change what an open excursion investigation found and did: laboratory check, microorganisms, cause, products and lots affected, actions, reference and impact assessment. Quality only. Whoever records cannot conclude.
---

## Common tasks

### Record the findings

1. Fill in the [[Laboratory and sampling check]], the [[Cause]] and the [[Products and lots affected]].
2. Add the [[Microorganisms identified]] where the excursion is microbial, the [[Actions]] and the [[Quality-system reference]].
3. Enter the [[Reason for change]] and select [[Save findings]].

### Name an impact assessment

1. Choose it in [[Impact assessment]]. It must be concluded before the investigation is.

## Good to know

- You can save before everything is filled in and come back; each save is a change in the history.
- Whoever records findings cannot conclude the investigation; another quality person does.
- Concluding needs the laboratory check, the cause and the products and lots affected. A Confirmed outcome also needs the actions.
- Saving with nothing different from what is stored is refused with "Nothing was changed."

## Purpose

Records the findings and follow-up of an open investigation.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.
- A concluded investigation returns to it with "EI-n is concluded: it no longer changes."

## Layout

- **Header**: title "Record findings · EI-n" and an introduction: "Record what the investigation found and did as it progresses. Whoever records findings cannot conclude the investigation."
- **Record** panel: Investigation.
- **Form sections**: Findings (Laboratory and sampling check, Microorganisms identified, Cause, Products and lots affected), Follow-up (Actions, Quality-system reference, Impact assessment), Change control (Reason for change), with a hidden expected revision. Buttons **Cancel** (to the investigation) and **Save findings**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Save findings** | Open | Quality | Saves; message "Findings of EI-n recorded."; returns to the investigation |
| **Cancel** | Always | Quality | Returns to the investigation |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Laboratory and sampling check | `Investigation.laboratory_check` | Text | No | Whether sampling, handling, incubation, media or the count explains the result: what was checked and what it showed |
| Microorganisms identified | `identification` | Text | No | What the identification of the isolates shows, where the excursion is microbial. The isolates recorded on the samples are listed with the investigation |
| Cause | `cause` | Text | No | The root cause found in the area, the utility, the people or the process, or that none was found |
| Products and lots affected | `effect` | Text | No | Which products and lots were made or exposed from the last satisfactory result to now, and what was decided about them |
| Actions | `actions` | Text | No | Corrective and preventive actions: cleaning, repairs, retraining, extra sampling, by whom and when |
| Quality-system reference | `quality_reference` | Text, max 200 | No | The deviation, investigation or CAPA record in the quality system |
| Impact assessment | `impact_assessment` | Choice (search) of assessments that are not withdrawn | No | The impact assessment that holds and decides on the lots affected. It must be concluded before the investigation is |
| Reason for change | audit reason | Text, max 2000 | Yes | Stored in the audit event |
| Expected revision (hidden) | `Investigation.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Checked on saving** (under lock): the investigation is open; the revision is unchanged ("Record changed. Reload before saving."); a withdrawn assessment is refused ("<label> was withdrawn."); "Nothing was changed."; "A reason is required."
- **Effect**: the values are stored, the revision rises by 1 and audit event `excursion_investigation.findings_recorded` records the before and after with your reason.
- **Independence**: this event makes you an author of the findings, so you cannot conclude the investigation.

## Related pages

- Excursion investigation record
- Conclude investigation
- Impact assessment (named here)
