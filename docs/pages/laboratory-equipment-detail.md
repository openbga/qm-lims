---
title: Equipment record
urls: laboratory:equipment_detail
views: laboratory.views.equipment_detail
templates: ops/record.html
models: worksheets.Worksheet, laboratory.Equipment, laboratory.Calibration, laboratory.Qualification, laboratory.DeviceConnection, laboratory.ResourceUse, core.ElectronicSignature, laboratory.InstrumentCheckPlan, laboratory.InstrumentCheck, laboratory.CheckReading
reviewed: 2026-12-15
summary: One instrument's fitness for use: its approved checks, readings, calibrations, qualification evidence, service state, data connection and recorded uses, with the actions that keep it fit or take it out of service.
---

## Common tasks
### Check the instrument

1. Under [[More]], quality can choose [[New check version]]. Another quality person selects [[Approve check version]].
2. As an analyst, select [[Record check]] to enter each reading and the reference used.
3. In [[Instrument checks]], choose [[Correct check]] to correct a mistake with a reason.

### Record or accept a calibration
1. Select [[Record calibration]]. It shows for the analyst and quality roles.
2. Fill in the form on that page. A failed calibration takes the equipment out of service at once.
3. In [[Calibrations]], select [[Accept]] in the row. It shows only to a reviewer, on a calibration awaiting acceptance that someone else recorded.
4. Sign with your PIN on that page.
### Take the equipment out of service or return it
1. Select [[Take out of service]] and give the reason on that page. It shows while the equipment is in service.
2. To return it, a quality user selects [[Return to service]] and signs an impact assessment of [[Uses to assess after failure]].
### Assess what a failure affected

1. Select [[More]] then [[Assess impact]]. Quality users only.
2. Set the period of concern on the form that opens and select [[Start assessment]].

### Record qualification evidence or print a label
1. Select [[Record qualification]] and fill in the form on that page.
2. A quality user who did not record it approves it on the qualification record.
3. Select [[Print label]] for the equipment's label: asset number, location, calibration status.
## Good to know
- A passing calibration counts only once a different reviewer accepts it. A failed one counts the moment it is recorded.
- Whoever took the equipment out of service, including by recording a failed calibration, cannot return it to service.
- A failed check takes the instrument out of service. Review uses since the previous pass. Only a signed return closes the assessment.
- The lot, test state and result shown for each use are read now, not as they were when the equipment was used.
- Calibrations and qualifications are never edited. A correction is a new record, and the history keeps every change.

## Purpose

Review the instrument's checks, calibrations, qualification, service state and recorded uses.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- Action buttons are shown only to roles that can use them; the server checks again.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action buttons, and the server refuses every action (403). Admin plus a laboratory role keeps that role's actions; independence rules (no self-review) apply to everyone.

## Layout

- A guided step that records a resource identifies the worksheet by its number and title. Select the work reference to open the worksheet.

- **Header**: breadcrumbs, title (the description), asset ID and fitness label, action buttons. While out of service, a red notice: "This equipment cannot be used. Returning it requires an independently accepted passing calibration and a signed impact assessment."
- **Details**: the facts below, starting with **Calibration due**.
- **Check versions** shows the newest version first, its state, references, limits, interval, whether a missing check blocks use and who drafted it. A notice identifies a check due today or overdue and whether it blocks use.
- **Instrument checks** shows up to 25 entries by original check time, newest first, with the outcome, reference and readings for each point, who recorded them and any correction link and reason. This and the versions table appear once there is a draft.
- **Device readings for checks** shows the latest 25 original answers, their point, outcome, analyst, time and check number or **Unused**. Appears only after a connected reading.
- **Calibrations**: every calibration, newest first: performed, due (inclusive), outcome, state, standard, certificate (a link when a URL was given), recorded by, and **Accept** where you may accept. Empty: "No calibration recorded. Equipment is not fit for use until a passing calibration is independently accepted."
- **Qualification evidence**: stage or use (links to the qualification), state (Awaiting approval, Approved, "Approved, starts <date>" before its valid-from date, Expiring soon (amber, effective and its last valid day within 30 days), Expired or Revoked), valid from, valid until, evidence reference. Empty: "No qualification evidence recorded." or, when not required, "Qualification is not required for this equipment."
- **Uses to assess after failure** (only while out of service): all affected uses, oldest first. Columns: used, work, lot, test, state, reportable result, tests in batch, by. For a result of an analytical test the work links to the test and the row shows its lot number (for a stability test, the study's lot), test code, current state and reportable result (blank until one is reported). For a QC batch the work links to the batch and the row shows how many tests are in it. Any other context shows only its raw label and the test code as recorded. Empty: "No recorded uses to assess."
- **Data connections**: every data connection, newest first: output format, serial settings (for example "9600 baud, 8N1, no flow control"), serial number ("Not reported by this format" for the A&D standard format), verification record, recorded (when and by whom) and ended (when and by whom, or "Current"). The note reads "Results can take readings from this instrument through its current data connection, in Chrome or Edge on the analyst's computer. Each reading keeps what the device sent." Empty: "No data connection. Values read from this instrument are typed."
- **Recent uses**: the latest 25, newest first (used, work, activity, test, by). Empty: "No use recorded."
- **Signatures**: signer, meaning, server time, record and bound revision, content hash prefix; "No signatures yet."
- **History**: audit events in order with changes, reasons and actors; "No history recorded."
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **New check version** under **More** | Quality role | Quality | Draft the next version, including all its points |
| **Approve check version** | Newest version is a draft by someone else. The author sees why they cannot approve it | Quality | Sign approval with immediate effect |
| **Record check** | There is an approved check | Analyst | Enter readings from the instrument or by hand |
| **Correct check** | Entry has no newer correction | Analyst | Add a correction with a reason |
| **Record calibration** | Recorder role | Analyst, Quality | Opens the calibration form |
| **Record qualification** | Scientific role. Look under **More** if the header is full | Analyst, Reviewer, Quality | Opens the equipment qualification form |
| **Assess impact** (under **More**) | Quality role | Quality | Opens New impact assessment with this equipment chosen, to assess the tests, lots, studies and certificates it may have affected. Changes nothing on this record |
| **Print label** | Always | Analyst, reviewer, quality, admin, auditor | Opens the label as a PDF to print: the asset number, description, category, location, calibration status with its due date (or that none is accepted), and the service state when not in service. Under More when the page already shows three secondary actions. Changes nothing |
| **Set data connection** (under **More**) | Quality role | Quality | Opens Set data connection, which records how readings are taken from the instrument and ends the current connection |
| **End data connection** (under **More**) | A connection is current | Quality | Opens End data connection |
| **Take out of service** (under **More**) | In service | Analyst, Reviewer, Quality | Opens the reason form |
| **Return to service** | Out of service, and you neither took the equipment out of service nor recorded a failed check or device reading awaiting assessment. Otherwise the header explains why you cannot sign | Quality | Opens the signed return-to-service page |
| **Accept** (in the table) | Calibration awaiting acceptance, not recorded by you | Reviewer | Opens the acceptance signing page |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Fitness label | — | Label | — | As on the list (Out of service, Not calibrated, Calibration failed, Calibration overdue, Not qualified, Check required, Due soon, Ready) |
| Calibration due | Due date of the latest counted calibration | Date; when overdue or due soon, the fitness label in its tone (Calibration overdue red, Due soon amber) with the date under it | — | First fact in Details; blank when the equipment has never been calibrated |
| Next instrument check | `InstrumentCheckPlan.interval_days` and `InstrumentCheck.checked_at` | Calendar date | — | Due on approval, then the day of the last passing check plus the interval |
| Category, Location | `Equipment.category`, `.location` | Text | — | Identity |
| Qualification required | `Equipment.requires_qualification` | Yes/No | — | Whether qualification evidence is part of fitness |
| Data connection | `DeviceConnection` (current) | Format and serial settings, or "None" | — | How readings are taken from the instrument now |
| Service state / Last status change / Changed by | `Equipment.state`, `.status_changed_at`, `.status_changed_by` | In service or Out of service; time with zone; user | — | Who last put it out of or into service; blank for equipment never changed |
| Uses: Work | `ResourceUse.context_type`, `.context_id` | Text or link | — | Work the resource was used for: the sample reference for sample work; for a native analytical test its label, lot number and sample reference (for a test of a stability pull "stability pull <pull>" in place of the sample), linking to the test; for a QC batch "QC batch <number>", linking to the batch; the raw context as recorded otherwise |
| Revision | `Equipment.revision` | Integer | — | Rises on every state change |

## Rules and hidden logic

- Calibration due dates and qualification periods follow the laboratory’s date format. Calibration performance and acceptance times include the time zone.
- **Uses to assess** covers failures since the last signed return. For checks, the period starts at the last effective pass before the first failure. For calibrations it starts at the prior accepted pass. When both apply, use the earlier start. If a pass is missing, all uses are shown.
- A failure takes the instrument out of service even if the check is optional. A missing check prevents use only when the approved version requires it. Corrections keep the original date. Only the current approved version can meet the requirement.
- Quality cannot sign a return while one of their own failed checks or device readings needs assessment.
- **Results named**: the lot, state, result and batch size are read when the page opens, so they show the current state of the test, not its state at the time of use. A test or batch that can no longer be found keeps its raw label.
- **Buttons**: Record calibration (Analyst, Quality) and Record qualification (Analyst, Reviewer, Quality) always show for those roles; Take out of service only while in service; Return to service only while out of service. The server re-checks role, independence and state when you open or save.
- **Data connection**: setting or ending one is audited on the equipment (`equipment.connection_set`, `equipment.connection_ended`) and shows under History. A connection does not make the instrument fit for use: the checks above still apply when a result records it.
- Signatures and history include those of the equipment's calibrations, qualifications, check versions and the checks and device readings shown here. An unknown ID returns 404.

## Related pages

- New check version, Approve check version, Record check and Correct check
- Calibration, out-of-service, return-to-service, qualification and data connection forms (use the action buttons)
- [Scan](/scan/)
- [Equipment](/laboratory/equipment/)
- [Calibrations](/laboratory/calibrations/)
- [Qualifications](/laboratory/qualifications/)
- [Worksheets](/worksheets/)
