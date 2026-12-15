---
title: New resource use
urls: laboratory:use_new
views: laboratory.views.use_new
templates: ops/form.html
models: laboratory.ResourceUse, quality.Sample, core.AuditEvent
reviewed: 2026-12-15
summary: Record the equipment and reagent lots you use for work on a sample. Each resource and your own qualification for the activity must be eligible now. Analyst role only.
---

## Common tasks
### Record a use
1. Enter [[Sample reference]] exactly as recorded and the method or activity code in [[Activity]].
2. Add [[Test code]] and [[Test profile revision]] if known.
3. Tick what you use under [[Equipment]] and [[Reagents and standards]].
4. Give a [[Reason or work context]] and select [[Record use]]. The Resource use list opens.
### Leave without recording
1. Select [[Cancel]] to return to the Resource use list. Nothing is saved.
## Good to know
- If any resource or your qualification is not eligible, nothing is recorded and the page lists each reason.
- Refused attempts are recorded in the audit trail.
- Only the analyst role can record a use. Reviewer and quality roles are refused.
- You need approved, current qualification for exactly this activity code. Upper and lower case are ignored.
- Rejected and used-up lots are not offered. Unfit equipment is listed, but choosing it is refused.

## Purpose

Record the equipment and reagents used for a sample, gated by their fitness and your own qualification.

## Who can use it

- Sign-in required. Role: Analyst only; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority, and independence rules (no self-review) still apply.

## Layout

- Breadcrumbs (Laboratory, Resource use, New use), title "New use", the introduction "Every resource and your own qualification for the activity must be eligible now. Refusals are audited.", the form in one panel, and a **Cancel** / submit row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record use** | Always | Role: Analyst only; others (including Quality and Reviewer) receive 403 | Saves and opens Resource use with "Recorded N eligible resource use(s)."; domain refusals appear as an error summary and your entries are kept (status 422) |
| **Cancel** | Always | Any | Returns without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Sample reference | `Sample.reference` | Text, max 80, trimmed | Yes | Sample the work is performed on, exactly as recorded; must exist ("No sample has this reference."). The use is stored against the sample's record number |
| Activity | `ResourceUse.activity` | Text, max 120 | Yes | Method or activity code; you need approved, current analyst qualification for it (matched case-insensitively) |
| Test code / Test profile revision | `ResourceUse.test_code`, `.profile_ref` | Text, max 80 / 120 | No | Context for the use; revision "If known." |
| Equipment / Reagents and standards | `ResourceUse.equipment`, `.reagent_lot` | Checkbox lists: all equipment; all lots except rejected and used-up ones | At least one in total | "Select at least one piece of equipment or reagent lot." |
| Reason or work context | `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the event |

## Rules and hidden logic

- Work marked for verification blocks use until a check performed after the work passes or a later passing calibration is independently accepted. The use keeps the work entry and the evidence of the pass.

- A missing instrument check prevents use when the approved version requires a pass for the current interval. A failure takes the instrument out of service. Open its [equipment record](/laboratory/equipment/) to see the check due.

- Eligible now means: you have an approved, current qualification for the activity and an active account; each equipment is in service, has a counting calibration that is a pass and not expired, and current approved qualification if it requires one; each lot is released, not rejected, not used up, opened where it has an in-use period, within its last day of use, not dated in the future, standardized where it is a volumetric solution, with a passing growth-promotion check and no failed check of it in use in force where it is a culture medium, and every lot it was prepared from (at any depth) is released, unrejected and within its last day of use. Other errors: "A reason is required."
- Every selected resource and you must be eligible now. If any is not, nothing is recorded as a use and the page shows "Work is blocked: …" naming each refusal (status 422). The refusal is audited as `resource.use_blocked` even though the action is rejected. The check runs with your account record, the selected equipment, the reagent lots and the lots they were prepared from, and your and the equipment's qualification records locked, so a qualification revocation or lot rejection being signed at the same moment is waited for and then applies.
- On success one use row is written per resource with the evidence relied on, plus the audit event `resource.used`.

## Related pages

- [Resource use](/laboratory/uses/) (Cancel returns here)
- [Equipment](/laboratory/equipment/) and [Reagents and standards](/laboratory/reagents/) show each resource's eligibility
