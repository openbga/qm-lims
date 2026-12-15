---
title: Yearly enrolment
urls: stability:enrolment
views: stability.programme_views.line_detail
templates: ops/record.html
models: stability.Protocol, stability.Study, stability.ProductionFacts, stability.NoProduction, quality.Lot, sampling.LotAssignment, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-14
summary: Check how many distinct lots count for a year of manufacture and primary packaging type. See which lots can start a study and which still need a production record.
---

## Common tasks

### Start a study for a counted year

1. Check the [[Material]], [[Year of manufacture]], [[Primary packaging]] and [[Rule]].
2. Find the lot in [[Candidate lots]]. Check [[Basis]] and whether the lot already counts.
3. Select [[Start study]]. Check the prefilled protocol, lot and packaging before recording the study.

### Place a lot in its year

1. Look in [[Lots to place]] for a lot without current production facts.
2. If you hold the quality role, select [[Record production facts]] or [[Correct production facts]].
3. Check the manufacturing record and save the year or date and every primary packaging type.

### Check a short count

1. Compare [[Distinct lots on study]] with [[Studies]]. Read the explanation for each study.
2. Look in [[Additional studies]] for work kept apart from the yearly count.
3. If no production is recorded and quality can verify that none occurred, select [[Confirm no production]].

## Good to know

- A lot counts once in each packaging type its production record supports, even across versions of this protocol.
- A late study counts for the year the lot was made. Its schedule still begins at the actual start date.
- [[No eligible lots recorded]] can mean that facts are missing. Check [[Lots to place]] before drawing a conclusion.
- A correction can move a study to another year or remove it from a count.

## Purpose

Inspect the evidence behind a single yearly count, identify work still needed and open the linked records.

## Who can use it

Analysts, reviewers, quality users, administrators and auditors can read this page after signing in. Analysts and quality users can start studies. Only quality records production and confirms none. The server checks each action separately.

## Layout

- The heading names the year and primary packaging. The protocol code, line status and details identify the rule.
- **Candidate lots** and **Lots to place** show available and missing evidence. A count in **Details** includes all lots still to place for the material.
- **Studies** and **Additional studies** show the time zero, state and reason a study counts or is excluded. **No production confirmations** appears when quality has made at least one statement.
- Signatures and history show the protocol approval and any confirmation events.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| Rule, lot, study or study protocol link | The record is listed | Any reader | Opens that record |
| Start study | A candidate has a matching current protocol and any needed assignment | Analyst or Quality | Opens New study with the current protocol, lot and packaging selected |
| Assign requirements first | A current specification requires an assignment the lot lacks | Analyst or Quality | Opens sampling for the lot |
| Record production facts or Correct production facts | A lot needs facts or its material changed | Quality | Opens the production form |
| Confirm no production | No current production facts or confirmation for this line | Quality | Opens a form for a reason |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Material and Rule | `Protocol.material`, `Protocol.code`, `Protocol.version` | Linked records | Display | The version governing the year |
| Year of manufacture and Primary packaging | `ProductionFacts.year`, `Protocol.annual_batches` | Local year and type | Display | Identify this line |
| Distinct lots on study | `Protocol.annual_batches`, `Study.lot` | Count of lots | Display | Number counted and number required |
| Lot, State, Manufacture and Basis | `Lot.number`, `Lot.state`, `ProductionFacts.year`, `ProductionFacts.manufactured_on`, `ProductionFacts.basis` | Text and date or year | Display | Source of each candidate's eligibility |
| Counted | Derived | Yes or No | Display | A study of this lot already counts on this line |
| Study, Packaging, Time zero, Study protocol and Enrolment | `Study.identifier`, `Study.packaging`, `Study.start_date`, `Study.state`, `Study.protocol`, `Study.additional_reason` | Text and date | Display | Study version, lot, actual start, late flag, status and counting decision |
| No production confirmed by, Recorded and Reason | `NoProduction.recorded_by`, `NoProduction.recorded_at`, `NoProduction.reason` | Person, time and text | When recorded | Current confirmation, with earlier statements kept in the history |

## Rules and hidden logic

- Full dates of manufacture and study starts use the laboratory’s date format. A year alone means no exact day was recorded.
- The current year uses the current version. A prior year uses the version in force on its last local day. No rule is applied before approval. The demonstration labels its synthetic prior year and keeps the real signing date. A link to a replaced current rule can return 404. Reopen the line from Stability.
- Studies from approved or superseded versions of the same code and material count together. Only the first qualifying study per lot counts. A study with Time zero before the current manufacture date or year stays visible and leaves the place open for a later start. A study after a significant change, significant deviation, reworking, reprocessing or recovery never counts. A packaging mismatch is explained on the line.
- Candidates are lots in quarantine or released, with matching current production facts and material. Dated records are newest first. For equal or year-only dates the newest lot record comes first. A replaced packaging type may have no current version for a new start.
- A short line with candidates is Due this year and Overdue in an earlier year. Reaching the count makes it Complete. Without eligible lots it shows No eligible lots recorded or No production confirmed. A record on an ineligible lot can prevent a confirmation of none.
- Opening this page records no signature, decision or audit event.

## Related pages

- [Stability and retention](/stability/)
- [Reminders](/planning/reminders/)
- [New study](/stability/studies/new/)
- The protocol, lot and study records linked on the page
