---
title: Return equipment to service
urls: laboratory:equipment_return
views: laboratory.views.equipment_return
templates: ops/sign.html
models: worksheets.Worksheet, laboratory.Equipment, core.ElectronicSignature, laboratory.InstrumentCheckPlan, laboratory.InstrumentCheck, laboratory.CheckReading
reviewed: 2026-12-15
summary: Sign the return of out-of-service equipment to service, with your assessment of work affected by failed calibrations or checks. Quality role only.
---

## Common tasks
### Assess the impact and return the equipment to service
1. Review [[Impact scope]] and each affected use listed below it.
2. Enter [[Signing username]], your [[Impact assessment]] and your [[Signature PIN]].
3. Select [[Sign and approve]]. The equipment record opens, back in service.
### Leave without signing
1. Select [[Cancel]]. If the page says you cannot sign, select [[Back to record]]. Nothing is signed.
## Good to know
- You cannot return equipment that you took out of service, including by recording its failed calibration.
- You need a current accepted calibration and any required qualification. After a failed calibration, a new pass must be accepted. A required check still due prevents use after return.
- If a use, failed check or failed calibration is recorded while you assess, signing is refused. Reload the page and reassess.
- Your assessment is stored with the uses it covered. For a decision on each affected record, use **Assess impact** on the equipment record.
- Re-enter your PIN for every signature. Five wrong PINs in a row lock it for 15 minutes, even though the action is refused.

## Purpose

Approve returning equipment to service after assessing the impact of its failure or removal, with meaning **approved**.

## Who can use it

- Sign-in required. Role: Quality.
- Other roles receive the standard 403 page.
- You cannot sign a return while your own failed check or device reading needs assessment. The refusal appears before PIN entry.
- A Quality user who removed the equipment from service (or whose calibration failure took it out; the status change is attributed to the recorder) cannot return it ("The person who removed equipment from service cannot return it."); equipment already in service shows "Equipment is already in service.". Both show the reason and no PIN control (403).
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority, and independence rules (no self-review) still apply.

## Layout

- A guided step that records a resource identifies the worksheet by its number and title. Select the work reference to open the worksheet.

- Breadcrumbs, then a signing dialog (a plain card without JavaScript): the asset and revision, the meaning, key facts (including one line for each use to assess, up to 50, oldest first, with the full list on the equipment record: the work with its link, test code, state and reportable result, or the number of tests in a QC batch; "More uses" gives the count not listed), signer, the link **Enroll or change your signature PIN**, the form, **Cancel** and the sign button. Opening the page never signs.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and approve** | Not denied | Role: Quality | Signs with meaning **approved**; returns to the record with a confirmation message |
| **Cancel** / Escape | Always | Any | Returns to the record; nothing is signed |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Description / Current state | `Equipment.description` and fitness | Display | — | The equipment and its fitness label (not the raw service state) |
| Impact scope | — | Display | — | How many failed calibrations and recorded uses this return assesses |
| Check / Device reading | `InstrumentCheck`, `CheckReading` | Identifier and time | — | Each failed check and failed device reading to assess |
| Affected use 1, 2, … | `ResourceUse` | Text or link | — | The work each counted use was recorded for, with the facts above. Display only: the signature binds the counted uses and failures, not this text |
| Signing username | — | Text | Yes | Must equal your own username |
| Impact assessment | `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the signature |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature; never shown again |
| Expected revision (hidden) | `Equipment.revision` | Integer | Yes | Revision shown when the page opened |
| Assessed checks (hidden) | — | List | When present | Failed checks and device readings shown when the page opened |
| Assessed scope (hidden) | — | Record numbers | Yes | The affected uses and failed calibrations counted when the page opened; must still match when you sign |

## Rules and hidden logic

- A signed return changes the service state. Any check or calibration required after maintenance or repair still needs a later pass. Recording or correcting work also changes the revision, so reopen a return form that has become stale.

- **Preconditions**: currently out of service ("Equipment is already in service."); you are not the person who removed it ("The person who removed equipment from service cannot return it."); the latest counting calibration is a pass ("A passing calibration after any failure must be independently accepted first.") and not expired ("The latest accepted calibration has expired."); approved current qualification when required ("Approved, current qualification evidence is required.").
- Failed checks and device readings count until a signed return, even after a correction. Uses since the previous passing check must be assessed, or all uses if there was no pass. The assessment records each failure under "Failed instrument checks assessed".
- The impact assessment also includes failures and recorded uses since the accepted passing calibration before the first unassessed calibration failure ("Failed calibrations assessed: …", "Affected uses assessed: …"). A later passing calibration does not shrink that list. The scope counted when the page opened is submitted with the form and compared under the equipment lock; if a failure (for example a late entry of an earlier failed calibration) or use was recorded after the page opened: "Recorded uses or failures changed while you assessed them. Reload and reassess." A missing or malformed scope: "The assessed scope is missing or invalid. Reload and reassess." Qualification must be approved and inside its validity dates.
- On success the equipment is In service, with you recorded as the person and time of the status change. Success message: "Equipment returned to service." A required check still due prevents use until it passes. The failures and uses assessed are listed on the equipment record before you sign, and the closed assessment window starts after this signature.
- **Identity, session and PIN**: you must type your own username and re-enter your signature PIN for every signature; a wrong username, wrong PIN, expired session or locked PIN is refused with an inline message and nothing changes. Failed PIN attempts are counted and audited even though the action is rejected (five failures lock the PIN for 15 minutes).
- **Stale page**: if the record changed after the page opened: "Record changed. Reload and review before signing."
- **Effect**: one transaction applies the change, raises the record revision by 1, writes the audit event `signed.<meaning>` and an immutable signature bound to the new revision.

## Related pages

- Equipment record
- [Worksheets](/worksheets/)
