---
title: Reagent lot record
urls: laboratory:reagent_detail
views: laboratory.views.reagent_detail
templates: ops/record.html
models: laboratory.ReagentLot, laboratory.ReagentCertificate, laboratory.ResourceUse, core.ElectronicSignature
reviewed: 2026-12-02
summary: One reagent, standard or prepared solution lot: its provenance, storage, opening, last day of use and release state, its certificate files, the solutions prepared from it and the work it was used for.
---

## Common tasks
### Release the lot for use
1. Select [[Release for use]]. It shows to a reviewer, on a lot awaiting release that someone else recorded, opened and attached files to.
2. Sign with your PIN on that page.
### Record the opening or attach a certificate
1. Select [[Record opening]] and enter the day on that page. It shows to the analyst and quality roles on a purchased lot not yet opened.
2. Or select [[Attach certificate]] and choose the file. It then appears under [[Certificate files]].
### Take the lot out of use
1. Select [[Record used up]] when the lot is finished (released lots only), or [[Reject lot]] when it must not be used.
2. Give the reason on that page. Rejection shows for the analyst, reviewer and quality roles until the lot is rejected. Once the lot has been used, only quality sees it, and signs.
### Assess what a failed lot affected
1. Select [[Assess impact]] (under [[More]] unless it is the main action). Quality users only.
2. Check the period and title on the form that opens; solutions prepared from the lot are included. Then see [[Impact assessments]] on the lot.
### Trace where the lot went
1. See [[Preparations from this lot]] for solutions made from it, and [[Uses]] for the latest work it was used for.
2. For a prepared solution, select the identifier under [[Source lot]] to open its source.
## Good to know
- When the lot cannot be used now, the notice under the header says why. A lot with an in-use period shows "Not opened" until its opening is recorded.
- The last day of use is the expiry date, or the end of the in-use period when that comes first. Expired is never set by hand.
- Rejection is permanent. Once a lot was used, quality rejects it with a signature and its results wait for an impact assessment.

## Purpose

Provenance, release state, preparations and recorded uses of one lot.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- Action buttons are shown only to roles that can use them; the server checks again.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action buttons, and the server refuses every action (403). Admin plus a laboratory role keeps that role's actions; independence rules (no self-review) apply to everyone.

## Layout

- **Header**: breadcrumbs, title (the name), identifier and state label (Rejected, Awaiting release, Used up, Expired, Expiring soon or Released), action buttons. A rejected lot also shows a red notice: "This lot cannot be used; prepared solutions from it are also blocked." When it was used, the notice adds "It was used from DAY: each result recorded with it or with a solution prepared from it is held from review and approval until a concluded impact assessment of this lot decides whether it was affected." and, when no assessment names it other than a withdrawn one, "No assessment of this lot has been started."
- **Notice under the header** for a lot that cannot be used: **Expired** (red), **Awaiting release** (blue) or **Not opened** (blue, a lot with an in-use period whose opening is not recorded), with the reasons the system gives when the lot is chosen for work (for example "Lot has not been independently released for use.", "Lot expired after YYYY-MM-DD." or "Lot has an in-use period of 30 days: record the day it was opened before it is used."). A used-up lot shows **Used up** (blue): "This lot takes no further use and no solution is prepared from it; solutions already prepared from it keep their own dates."
- **Details** start with **Last day of use**: the date, with "(end of the in-use period)" added when that period ends before the expiry date; while the lot is expired or expiring soon the status label in its tone (Expired red, Expiring soon amber) with the date under it. Then Kind, Supplier (a link to the supplier record when the lot names one from the register), Supplier lot, Received or prepared, Expiry date, Storage condition, In-use period after opening, Opened, Used up, and the other facts in Fields.
- **Certificate files**: file name (download link), What it is, Size, SHA-256, Attached (time and person). Empty: "No certificate file is attached. The certificate reference above, if any, names the document kept elsewhere."
- **Preparations from this lot**: identifier (link), name, state for every solution that names this lot as its source. Empty: "No prepared solutions record this lot as their source."
- **Uses**: the latest 25 (used, work, activity, by; the Work label is the sample reference for sample work; for an analytical test its label, lot number and sample reference, linking to the test; for a QC batch "QC batch <number>", linking to the batch; otherwise the raw context as recorded). Empty: "No use recorded."
- **Impact assessments**: the assessments whose cause is this lot, newest first: Assessment (identifier with its title), Period of concern (from to until) and Status. Empty: "No impact assessment names this lot as its cause."
- **Signatures**: signer, meaning, server time, record and bound revision, content hash prefix; "No signatures yet."
- **History**: audit events in order with changes, reasons and actors; "No history recorded."

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Release for use** | Awaiting release; not recorded by you, its opening not recorded by you and none of its certificate files attached by you | Reviewer | Opens the release signing page |
| **Record opening** | Lot not rejected or used up, not a prepared solution, opening not recorded; it is the primary button on a released lot with an in-use period | Analyst, Quality | Opens the Record opening form |
| **Attach certificate** | Lot not rejected or used up | Analyst, Quality | Opens the Attach certificate form |
| **Record used up** | Released lot, not used up | Analyst, Reviewer, Quality | Opens the reason form |
| **Reject lot** | Not already rejected (a used-up lot too); for a lot that was used, to Quality only | Analyst, Reviewer, Quality (Quality only once the lot was used) | Opens the reason form, or for a used lot the signing page |
| **Assess impact** | Quality role. The main action when the lot is rejected, was used and no assessment names it (a withdrawn one does not count); otherwise under **More** | Quality | Opens New impact assessment with this reagent or standard lot chosen. Changes nothing on this record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Kind, Supplier, Supplier lot | `ReagentLot.kind`, `.registered_supplier`, `.supplier`, `.lot_number` | Text | — | Identity. Supplier is the register supplier (link) or, on a lot recorded without one, the name typed then; blank for a prepared solution |
| Last day of use | `ReagentLot.last_use_on` | Date, inclusive | — | Computed by the database: the expiry date, or the opening day plus the in-use days minus one when that is earlier |
| Received or prepared / Expiry date | `ReagentLot.received_on`, `.expiry_date` | Dates, inclusive | — | Provenance and the date from the label or preparation |
| Storage condition | `ReagentLot.storage_condition` | Text | — | Blank on lots recorded before it was asked for |
| In-use period after opening | `ReagentLot.in_use_days` | Days | — | Shown when set |
| Opened | `ReagentLot.opened_on`, `.opened_by` | Date and person | — | The opening day and who recorded it; "Not recorded" on a purchased lot not yet opened; blank for a prepared solution |
| Used up | `ReagentLot.used_up_at`, `.used_up_by` | Time and person | — | Shown once recorded |
| Certificate files | `ReagentCertificate.filename`, `.description`, `.size`, `.sha256`, `.uploaded_at`, `.uploaded_by` | File list | — | Files kept unchanged with their checksum |
| Assigned purity | `ReagentLot.assigned_purity`, `.purity_unit` | Decimal with unit, trailing zeros trimmed | — | Certified or assigned value; blank when none |
| Source lot | `ReagentLot.parent` | Link | — | For prepared solutions |
| Preparation | `ReagentLot.preparation_note` | Text | — | Diluent, amounts and calculation |
| Certificate | `ReagentLot.certificate_ref`, `.certificate_url` | Link (reference as label) or text | — | External evidence; untrusted link |
| Recorded by | `ReagentLot.recorded_by` | User | — | Who recorded the lot |
| Released | `ReagentLot.released_at` | Time with zone | — | Signature time of release; blank until released |
| Revision | `ReagentLot.revision` | Integer | — | Rises on release, rejection, opening, used up and each attached file |

## Rules and hidden logic

- **Buttons**: Release for use shows to Reviewers other than the recorder, the person who recorded the opening and anyone who attached a certificate file, on lots awaiting release; Record opening and Attach certificate to Analyst and Quality; Record used up to Analyst, Reviewer and Quality on a released lot; Reject lot to Analyst, Reviewer and Quality on any lot not yet rejected that was never used, and to Quality alone once it was used (a recorded use, a solution prepared from it, or a use of such a solution), including released and used-up ones. The server re-checks on open and save.
- **State label** (one, in this order): Rejected, Awaiting release, Used up, Expired (last day of use passed), Expiring soon (within 30 days), Released. The label looks at this lot only.
- **Used**: a lot is refused for work when it is used up, has an in-use period and no opening recorded (or dated in the future), is past its last day of use, or has a source lot past its last day of use.
- Signatures and history are those of this lot only. An unknown ID returns 404.

## Related pages

- Release, opening, certificate, used-up and reject pages (use the action buttons); source lot and preparations link to their own records
- [Resource use](/laboratory/uses/)
- [Reagents and standards](/laboratory/reagents/)
