---
title: New version of a method
urls: catalog:method_version_new
views: catalog.views.method_version_new
templates: catalog/form.html
models: catalog.MethodRevision, catalog.MethodQCCheck, catalog.MethodCalculationInput
reviewed: 2026-12-14
summary: Create the next draft version of a method. It starts with the calculation, inputs, file import, suitable resources, resource options and reviewer qualification of the latest version, and its QC checks when it runs in a QC batch.
---

## Common tasks
### Create a new version
1. Enter the [[Technique]], [[Controlled procedure]], suitability and [[Effective period]]. They are not copied from the latest version.
2. Give the [[Reason for change]] and select [[Create draft version]]. The method record opens.
3. Adjust the copied QC checks, suitable resources and calculation there, then ask another quality user to approve it.
### Keep or change the sample holding time
1. Under [[Sample holding time]], check [[Holding time]], [[Holding time in]] and [[Held at]]. They start as in the latest version.
2. Clear [[Holding time]] and [[Held at]] if the new version states none.
### Keep the batch QC checks
1. Tick [[Runs in a QC batch]] to copy the QC checks of the latest version. Left clear, none are copied.
## Good to know
- You can replace the suitability on the draft later with [[Suitability evidence]] on the method record, using an approved evidence record of the method or another external reference.
- The two resource options, Reviewers qualified for the method and the sample holding time (time, unit and Held at) start as in the latest version. Every other field starts empty.
- The calculation and inputs are copied whatever the status of the latest version, so an incomplete calculation stays incomplete until you fix it.
- When approved, this version retires an earlier approved version it overlaps, from its start or from the moment of approval if that is later.
- You become the author, so another quality user must approve this version.

## Purpose

Creates the next draft version of a method.

## Who can use it

- Sign-in required. **quality** role only; others receive 403 Forbidden.
- The **admin** role alone does not grant this page: opening or submitting it returns 403 Forbidden. An administrator who also holds the quality role acts with that role only, with no exception to the independence rules.

## Layout

- **Breadcrumbs**: Specifications and methods, Methods, method code, New version. Title: "New version of" and the code.
- **Intro**: "The new draft copies the QC checks (when it runs in a QC batch), the calculation and its inputs, the file import and the suitable instruments, reagents and standards of the latest version. The resource options, the reviewer qualification and the sample holding time start as in that version."
- **Form sections**: Procedure, "Resources recorded with results", Review, "Sample holding time", Suitability, Effective period, Change control.
- **Buttons**: **Cancel** (back to the method) and **Create draft version**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Create draft version** | Always | Quality | Creates draft version N+1, shows "Draft <code> vN created." and returns to the method record |
| **Cancel** | Always | Quality | Returns to the method |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Technique | `MethodRevision.technique` | Text, max 120 | Yes | Help: "e.g. HPLC-UV, FTIR, plate count." |
| Summary | `MethodRevision.summary` | Text | No | Free description; shown on the method record (when entered) and on the approval page. |
| Controlled procedure | `MethodRevision.document_ref` | Text, max 160 | Yes | Help: "Document ID and revision of the approved procedure." |
| Runs in a QC batch | `MethodRevision.requires_batch` | Checkbox | No | Help: "If set, add the batch QC checks to the draft before approval." |
| Records an instrument | `MethodRevision.requires_equipment` | Checkbox | No | Help: "If set, every result and batch QC entry must record at least one instrument." Fixed at creation; starts as in the latest version. |
| Records a reagent or standard | `MethodRevision.requires_reagent` | Checkbox | No | Help: "If set, every result and batch QC entry must record at least one reagent or standard lot." Fixed at creation; starts as in the latest version. |
| Reviewers qualified for the method | `MethodRevision.requires_review_qualification` | Checkbox | No | Help: "If set, whoever reviews or returns a result of this version needs an approved, current qualification to review this method, beyond the reviewer role." Fixed at creation. Starts as in the latest version. |
| Holding time | `MethodRevision.holding_hours` | Whole number, at least 1 | No | Help: "The longest time from sampling to the start of testing, as the validated method states it. Leave blank when it states none." Stored in hours; days are 24 hours. From 1 hour to 365 days. Fixed at creation. Starts as in the latest version. |
| Holding time in | — | Hours or Days, initial Hours | Yes | The unit of Holding time. |
| Held at | `MethodRevision.holding_condition` | Text, max 120 | No | Help: "How the sample is kept until testing, e.g. 2–8 °C, protected from light." Needs a Holding time. Fixed at creation. Starts as in the latest version. |
| Suitability basis | `MethodRevision.suitability_kind` | Method validation, Compendial method verification, Method transfer, Documented fitness for intended use | Yes | Kind of evidence of suitability for intended use. |
| Suitability evidence | `MethodRevision.suitability_ref` | Text, max 200 | Yes | Help: "Stable ID or location of the approved validation or verification report." |
| Effective from (time zone) | `MethodRevision.effective_from` | Date and time | Yes | Start of the effective period, inclusive. |
| Effective until (time zone) | `MethodRevision.effective_until` | Date and time | Yes | Exclusive end. Help text: "Exclusive end. Approving a later version that overlaps ends this one earlier." |
| Reason for change | `MethodRevision.change_reason` | Text, max 2000 | Yes | Why this change is made; stored on the new record and in its audit event. |


## Rules and hidden logic

- **Numbering**: highest existing version number plus one. The form is not prefilled from earlier versions, except the two resource options, Reviewers qualified for the method and the sample holding time (Holding time, Holding time in and Held at), which start as in the latest version. A time of whole days shows in Days, otherwise in Hours.
- **Sample holding time**: when a Holding time is given, the version states that testing of a sample must start within it after sampling, held at the condition. It is frozen with the approval; each test assigned under the version reads it from the approved version, whose content never changes. Refused: "Enter the holding time the condition applies to." (a condition without a time); "The holding time is from 1 hour to 365 days (8760 hours)."; "The condition the sample is held at is at most 120 characters, without leading or trailing spaces." The software evaluates nothing here; the laboratory states the time from its validated method.
- **QC checks**: if "Runs in a QC batch" is ticked and an earlier version exists, its QC checks (from the highest-numbered version) are copied into the draft. Otherwise none are copied.
- **Calculation**: the latest version's formula, result unit, decimals and inputs are copied into the draft whatever its status, so a copy of an incomplete draft stays incomplete until fixed. Change them with the calculation pages on the method record.
- **File import**: the latest version's file import, if any, is copied into the draft. Change or clear it on the method record.
- **Suitable resources**: the latest version's suitable instruments, reagents, reference standards and prepared solutions are copied, each with its use options, whatever the status of the latest version. Add or remove lines on the method record.
- **Interval**: "The effective end must be after the start." Overlap with approved versions is worked out only at approval, where this version retires an earlier approved version whose period it overlaps (see Approve method version).
- **Audit**: `method_revision.created` with your reason.
- Enter both times in the laboratory time zone shown beside **Effective from** and **Effective until**. The date and time pickers use the same zone, which defaults to UTC.
- **Form behaviour**: the page shows "Fields marked * are required. The change is recorded in the audit trail with your reason." An invalid or refused submission returns the form with status 422, keeps your entries and shows an error summary ("Check the highlighted field(s) below. Your entries were kept.") plus refusals from the server as form-level errors.

## Related pages

- Method (record page).
