---
title: New method
urls: catalog:method_new
views: catalog.views.method_new
templates: catalog/form.html
models: catalog.Method, catalog.MethodRevision
reviewed: 2026-12-14
summary: Create a method with its draft version 1, linking the controlled procedure and the evidence that it suits its intended use. Only the quality role can create methods.
---

## Common tasks
### Create a method
1. Enter the [[Code]] and [[Title]], then the [[Technique]] and the [[Controlled procedure]].
2. Choose the [[Suitability basis]] and enter the [[Suitability evidence]].
3. Set the [[Effective period]] and the [[Reason for change]], then select [[Create draft]]. The method record opens.
4. Add batch QC checks or a calculation there if needed. Another quality user then approves the version.
### State the sample holding time
1. Under [[Sample holding time]], enter the [[Holding time]] and choose [[Holding time in]] Hours or Days.
2. Enter [[Held at]] to say how the sample is kept until testing. Leave all three as they are when the method states no holding time.
### Make a method that runs in a QC batch
1. Tick [[Runs in a QC batch]]. Add at least one batch QC check on the method record before approval.
### Require an instrument or reagent with every result
1. Tick [[Records an instrument]] or [[Records a reagent or standard]]. Every result and batch QC entry must then record one.
## Good to know
- The code and title cannot be changed after creation, and the draft's content is fixed except its suitability. To change other content, create a new version.
- You become the author of version 1, so another quality user must approve it.
- Tests cannot rely on the method until a version is approved.
- The effective end is exclusive. Approving a later overlapping version ends this one earlier.
- The sample holding time is fixed with the draft. Tests started after it need quality to accept the late start before they can be reviewed.

## Purpose

Creates a method and its draft version 1, linking the controlled procedure and suitability evidence.

## Who can use it

- Sign-in required. **quality** role only; others receive 403 Forbidden.
- The **admin** role alone does not grant this page: opening or submitting it returns 403 Forbidden. An administrator who also holds the quality role acts with that role only, with no exception to the independence rules.
- Another quality user must approve the version.

## Layout

- **Breadcrumbs**: Specifications and methods, Methods, New method.
- **Intro**: "Link the controlled procedure and the evidence that the method is suitable for its intended use. Another quality approver signs the version before tests can rely on it."
- **Form sections**: Method, Procedure, "Resources recorded with results", Review, "Sample holding time", Suitability, Effective period, Change control.
- **Buttons**: **Cancel** (to the Methods list) and **Create draft**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Create draft** | Always | Quality | Creates the method and draft version 1, shows "Method created with draft version 1." and opens the method record |
| **Cancel** | Always | Quality | Returns to Methods |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Code | `Method.code` | Slug, max 60, unique | Yes | Stable identifier. |
| Title | `Method.title` | Text, max 200 | Yes | Method title. |
| Technique | `MethodRevision.technique` | Text, max 120 | Yes | Help: "e.g. HPLC-UV, FTIR, plate count." |
| Summary | `MethodRevision.summary` | Text | No | Free description; shown on the method record (when entered) and on the approval page. |
| Controlled procedure | `MethodRevision.document_ref` | Text, max 160 | Yes | Help: "Document ID and revision of the approved procedure." |
| Runs in a QC batch | `MethodRevision.requires_batch` | Checkbox | No | Help: "If set, add the batch QC checks to the draft before approval." |
| Records an instrument | `MethodRevision.requires_equipment` | Checkbox | No | Help: "If set, every result and batch QC entry must record at least one instrument." Fixed at creation. |
| Records a reagent or standard | `MethodRevision.requires_reagent` | Checkbox | No | Help: "If set, every result and batch QC entry must record at least one reagent or standard lot." Fixed at creation. |
| Reviewers qualified for the method | `MethodRevision.requires_review_qualification` | Checkbox | No | Help: "If set, whoever reviews or returns a result of this version needs an approved, current qualification to review this method, beyond the reviewer role." Fixed at creation. |
| Holding time | `MethodRevision.holding_hours` | Whole number, at least 1 | No | Help: "The longest time from sampling to the start of testing, as the validated method states it. Leave blank when it states none." Stored in hours; days are 24 hours. From 1 hour to 365 days. Fixed at creation. |
| Holding time in | — | Hours or Days, initial Hours | Yes | The unit of Holding time. |
| Held at | `MethodRevision.holding_condition` | Text, max 120 | No | Help: "How the sample is kept until testing, e.g. 2–8 °C, protected from light." Needs a Holding time. Fixed at creation. |
| Suitability basis | `MethodRevision.suitability_kind` | Method validation, Compendial method verification, Method transfer, Documented fitness for intended use | Yes | Kind of evidence of suitability for intended use. |
| Suitability evidence | `MethodRevision.suitability_ref` | Text, max 200 | Yes | Help: "Stable ID or location of the approved validation or verification report." |
| Effective from (time zone) | `MethodRevision.effective_from` | Date and time | Yes | Start of the effective period, inclusive. |
| Effective until (time zone) | `MethodRevision.effective_until` | Date and time | Yes | Exclusive end. Help text: "Exclusive end. Approving a later version that overlaps ends this one earlier." |
| Reason for change | `MethodRevision.change_reason` | Text, max 2000 | Yes | Why this change is made; stored on the new record and in its audit event. |


## Rules and hidden logic

- **Code**: "This method code already exists." If another request saves the same code at the same moment (for example a double submission), the page shows "Another request saved a conflicting record at the same time. Reload and try again." and nothing is created.
- **Interval**: "The effective end must be after the start." (form) and "The effective end must be after the effective start." (server).
- **QC checks**: creating a batch method does not add checks. Add at least one on the method record before approval ("A method that runs in a QC batch needs at least one QC check.").
- **Review**: when ticked, the version is approved asking for qualified reviewers. Reviewing or returning a test of it then needs a qualification to review the method (see Qualifications); the reviewer role alone is not enough. The test freezes this with its method version.
- **Sample holding time**: when a Holding time is given, the version states that testing of a sample must start within it after sampling, held at the condition. It is frozen with the approval; each test assigned under the version reads it from the approved version, whose content never changes. Refused: "Enter the holding time the condition applies to." (a condition without a time); "The holding time is from 1 hour to 365 days (8760 hours)."; "The condition the sample is held at is at most 120 characters, without leading or trailing spaces." The software evaluates nothing here; the laboratory states the time from its validated method.
- **Resources and calculation**: the two resource options are frozen with the version and published to the testing module, which refuses a result or batch QC entry that records none of that kind. A calculation is added on the method record after creation (formula, inputs, result unit, decimals); a method with a calculation must be reported as a numeric test in the same unit.
- **Audit**: `method.created` and `method_revision.created` with your reason. No signature yet.
- **Draft content** is fixed at creation; change it by creating a new version. The exception is the suitability: on the draft, **Suitability evidence** on the method record can replace the basis and reference given here with an approved evidence record of the method or another external reference.
- Enter both times in the laboratory time zone shown beside **Effective from** and **Effective until**. The date and time pickers use the same zone, which defaults to UTC.
- **Form behaviour**: the page shows "Fields marked * are required. The change is recorded in the audit trail with your reason." An invalid or refused submission returns the form with status 422, keeps your entries and shows an error summary ("Check the highlighted field(s) below. Your entries were kept.") plus refusals from the server as form-level errors.

## Related pages

- [Methods](/catalog/methods/)
- Method (record page), opened after creation.
