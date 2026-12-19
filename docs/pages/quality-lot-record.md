---
title: Export record
urls: quality:lot_record
views: reporting.views.lot_record_export
templates: reporting/lot_record.html, reporting/pdf/lot_record.html, reporting/pdf/_lot_record_entry.html
models: quality.Lot, core.AuditEvent, core.ElectronicSignature, core.AuditReview, analytical.RawDataFile, reporting.ReportVersion, impact.Item, nonconformances.LabOpsRequest, manufacturing.Batch, manufacturing.Link, sampling.SamplePreparation, catalog.InspectionDecision, quality.QualityEventLink, quality.QualityEventDeadline, suppliers.Reconfirmation, stability.ProductionFacts, stability.StabilityReport, stability.StabilityReportStudy, worksheets.Worksheet, worksheets.Entry, worksheets.Checklist, worksheets.ReadingOrigin, analytical.Observation
reviewed: 2026-12-19
summary: Download one lot's complete record as a single ZIP file, to keep or hand over for an inspection or review. Exporting changes nothing and is recorded in the lot's audit trail.
---

## Common tasks
### Download the lot's record
1. Check [[What the record holds now]] for what the package will contain.
2. Say why you export it in [[Purpose of the export]], for example an inspection request.
3. Select [[Download the record]]. The ZIP file downloads and the page stays open.
### Check a downloaded copy
1. Open record.pdf. Its first page says whether every stored checksum and hash matched.
2. To check the files, compare them with SHA256SUMS in the same folder.
3. Compare plan and site references in the printed entries and audit trail. For an exact copy of an ID, use record.json because copying from a PDF can change the spacing.
## Good to know
- Only admin, quality and auditor can export, because the package includes the audit trail.
- Each export is recorded on the lot with your name and the purpose. The lot's record revision does not change.
- The package is read at one instant. A change saved while it is built is not in it.
- The export includes current configuration and all notes and references on worksheets for this lot’s samples. Standalone worksheets stay outside this package.
- A checksum that does not match is reported on the first page, not hidden, and the download still proceeds.

## Purpose

Downloads one lot's complete record as a single ZIP file, to keep or to hand over for an inspection, an annual product review or a complaint. Exporting changes nothing in the record; it is recorded in the lot's audit trail.

## Who can use it

- Sign-in required. Opening the page and downloading require **admin**, **quality** or **auditor**, the roles that read the audit trail. Others receive 403, and the lot page does not show them **Export record**.
- The role is checked again when the download is built and when the export is recorded. An account deactivated or without these roles in the meantime receives 403 and nothing is recorded.
- An unknown lot returns 404.

## Layout

- **Header**: breadcrumbs "Material lots › lot number › Export record", the title "Export record · lot number" and the line "One file holding the lot's complete record, to keep or hand over for an inspection or a review. Exporting changes nothing in the record."
- **What the record holds now** card: Lot (a link to the lot, with the material), Status and Record revision, then a table of what an export would hold now: one row per kind of the lot's own records that has at least one record (for example Receipt details, Expiry and retest dates, Samples, Worksheets, Worksheet entries, Worksheet reading origins, Aliquots of samples, Preparations of samples and aliquots, Tests, Observations, Raw-data files, Investigations, Certificates of analysis, Holds, Reassessments, Tests of reassessments, Records in impact assessments, Nonconformances, Quality event links, Quality event due dates), then Configuration these records name, Audit trail events, Electronic signatures, and Files (raw data and issued certificates).
- **The package** card: what the ZIP file contains (record.pdf, record.json, files, manifest.json and SHA256SUMS), that the stored checksums are recomputed and the first page of the printed copy says whether each matched, and that configuration is included as it stands at the export.
- **Form**: the note "Fields marked * are required. The export is recorded in the lot's audit trail with your name, the purpose and the package's SHA-256.", Purpose of the export (help: "For example an inspection request, an annual product review or a customer complaint. It is printed in the record and kept with the export in the audit trail."), then **Cancel** and **Download the record**. Errors appear above the form.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Download the record** | Always | Admin, quality, auditor | Builds the package and downloads it as `<lot number>-record-<time>.zip`, with the time in UTC (for example `LOT-TEST-001-record-20261116T101500Z.zip`); records the export in the lot's audit trail. The page stays as it is; the button shows that the request is running and is usable again after a few seconds |
| **Cancel** | Always | Any viewer | Returns to the lot record without exporting |
| Lot number link | Always | Any viewer | Opens the lot record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Purpose of the export | `AuditEvent.reason` of the export | Text, max 500 | Yes | Why the record is exported, for example an inspection request. Printed on the first page of the record, stored in record.json and manifest.json, and kept as the reason of the export's audit event |
| Lot, Status, Record revision | `Lot.number`, `material`, `state`, `revision` | Text, integer | — | The lot as it stands when the page is opened |
| Record counts | — | Integers | — | What an export would hold if it were made now; the package counts what it read at its own instant |

## Rules and hidden logic

When laboratories are registered, the PDF and electronic copy identify the site and lab. When the lot names a client, the export includes the client code and name and the linked directory entry. Other clients stay outside the package. Export covers this laboratory only.

The printed record uses the issuing laboratory in force at export, when available. The manufacturer, batch number, distinct supplier and date of manufacture appear where recorded. Each certificate in the package keeps its own issued details.

- **Additional testing** lists each AT-n record with its event, sample, state, signed comparison and follow-up where present. **Tests after release for an event** lists its tests separately from release testing and reassessments. Their supporting evidence, uses, investigations, signatures and history are included. The corresponding sections in `record.json` are `additional_testing` and `additional_tests`.

- The printed record groups the current numbered results with each sample-unit plan and shows the outcome once evaluated. It also keeps the original observations and any corrections.

- **Worksheet reading origins** links each reviewed worksheet revision used for a reading to its original observation. A correction leaves that link on the first observation. The audit trail includes who recorded it and when.
- When a worksheet names a lot sample, the package includes the worksheet, every version of its entries, any checklist and method it names, resource uses, signatures and worksheet audit history. A free-form entry includes any plan, cited record ID, revision, register, structure notation with its format and site checksum. The original site file stays outside the export. Standalone worksheets stay outside the package. Notes added after issue leave signed decisions and certificates unchanged.

- **Production facts** includes the lot's manufacture year or date, primary packaging, recorded material, basis, attribution, reasons and earlier entries. The audit trail includes their recording and correction. This lot export does not include the yearly counts or other lots in its stability programmes.
- For inspection by lot size the export includes each signed selection with its receipt, preceding decision, supporting site record and lot revision. The frozen requirement assignment retains the selected plan for each source, including alternatives.
- **Supplier comparisons** includes each signed comparison of this lot, its counted receipts, the results compared, the reason, signature and audit history. The lot export omits an unsigned comparison that is still due.
- The printed and electronic lot record explain which tests require individual evidence and why supplier and composite results cannot substitute. The sample sources identify each container, amount, storage and composite membership. Follow the sample and test references to the original readings, repeat history and signatures. The signed disposition retains the exact results counted.

- **One instant**: the package is read in one repeatable-read, read-only database transaction, so every part describes the same moment. A change saved while the package is built is not in it.
- **What it holds**: the lot's own records, found by their links to the lot: the lot; receipt details, with corrections; production facts and their corrections; expiry and retest dates, with corrections; supplier certificates, their stated results and withdrawals; supplier results proposed or accepted in place of tests; requirement assignments; samples and sampling records with deviation reviews; the receipts of its samples in the laboratory (section "Receipts of samples in the laboratory") and their custody, moves and disposal (section "Custody of samples"); the aliquots taken from them (section "Aliquots of samples") and their custody, moves and how each ended (section "Custody of aliquots"), all preparation entries with their procedure references, versions, corrections and withdrawals (section "Preparations of samples and aliquots"), manual results; stability studies, pulls, reserve samples, retention obligations and holds; the stability reports of its studies and the protocol summaries that hold one of them, each with the content it froze (sections "Studies held by stability reports" and "Stability reports and summaries"); its reassessments after release (section "Reassessments"); tests, the tests of the lot's stability pulls (which are not part of its release testing) and the tests of its reassessments (section "Tests of reassessments", likewise not part of its release testing); their observations, the plates of counts read on plates (section "Plates"), raw-data files, the quantities of sample they used (sections "Quantities of samples used" and "Withdrawals of quantities of samples used"), investigations and investigation entries; the isolates picked from the tests, each with every identification of it (sections "Isolates" and "Identifications of isolates"); the QC batches the tests used, with their checks; certificates of analysis, every issued version and, for a withdrawn certificate, its list of recipients to notify with any signed reason why no one needs a notice (section "Recipient lists of withdrawn certificates"), each listed recipient with how it was listed and any signed statement that it cannot be notified (section "Recipients of withdrawn certificates") and the notifications of its recipients (section "Notifications of withdrawn certificates"); the records of impact assessments that name the lot, one of its tests, a stability study of it or one of its certificates, each with its decision and follow-up (section "Records in impact assessments"; the assessments themselves also name other lots' records and are read on their own pages); the nonconformance of each of the lot's investigations and of each impact assessment that names one of its records (section "Nonconformances"), and the request of each that was sent to OpenBGA Lab Ops, with who asked, the delivery attempts, the number and link returned and when, or who cancelled it and why (section "Lab Ops nonconformance requests"; a signed conclusion that kept a waiting request names the request); and the instruments, reagent lots and contract laboratory reports used for any of these. Records of other lots are never included, except what a protocol summary holding one of the lot's studies froze about the protocol's other studies and their lots; a QC batch shared with other lots brings only the batch and its checks.
- **Lab Ops**. Investigation requests include the message sent. An impact assessment can name other lots, so the message, address and delivery key for that assessment stay out of both copies. The receipt and its link remain in the lot record.
- **Manufacturing references** include this lot's links and corrections ("Material use in manufacturing"), the batches they name ("Manufacturing batches") and those batches' shipment references and history ("Shipments of manufacturing batches"). After the lot's last link to a batch is withdrawn, later shipment entries on that batch are excluded. The export omits other lots' links and QC records. The references leave the signed lot decision unchanged.
- **Quality event links** include the external references on this lot and the results of its tests, stability pulls, reassessments and additional testing. Corrections, withdrawals, their reasons and audit events travel with the export. The external records themselves stay in the quality system.
- **Quality event due dates** include each date entry that applied to the lot or its submitted results once, with updates, clearances, reasons and audit events. An update identifies the previous entry by number. Dates and reasons that applied only to links on other lots stay out.
- **Configuration**: the rule sets, materials, specifications and their versions, methods and their versions, sampling plans and their versions, suppliers and supplier qualifications, equipment, reagent and standard lots, contract laboratories and their approvals, and stability protocols that the lot's records name, as they stand at the export. This includes every rule set the lot was under and the specification, method and rule set versions frozen in its requirements. A later version that replaced one of them is not included unless the lot's records name it. Their signatures are included; their own history is not.
- **Signatures and audit trail**: every signature on these records, and every audit trail event on the lot's own records, with the audit trail reviews that covered any of them. Accounts appear by name and username only; passwords, PINs and their hashes are never exported.
- **record.pdf**: the printed copy. The first page names the lot, the export time in UTC, who exported it and why, the export ID and the release that produced it, and says whether every stored checksum and hash matched. Then the fields in scope for this lot, for each of the lot's own records whether the audit trail shows it being entered and how many events acted on it later; each signature with the signer's name, meaning, date and time and the revision signed; the audit trail, oldest first, with what each change replaced (before → after) or, for an event that states no earlier values, what it recorded; the audit trail reviews; the files; and the checks. Structured values longer than 2000 characters, and audit trail values longer than 300 characters, are shortened in the printed copy only.
- **record.json**: the electronic copy, schema `oq.lot-record/1`. All stored fields in scope for this lot, decimals as text exactly as stored; times in ISO 8601 UTC; for each record type the label, kind and choices of each field. The definitions for external quality links and due dates appear only with their corresponding records.
- **Files**: raw-data files under `files/raw-data/` and issued certificate versions under `files/certificates/`, byte for byte: each version's PDF and, for a version issued with it, its certificate data as `<number>-v<N>-data.json`. Names are reduced to letters, digits, spaces, dots, hyphens and underscores, so no name leads outside the folder: an uploaded file keeps only its own name, and a lot or certificate number keeps every part with other characters replaced by `_` (lot `L/2026/007` gives `L_2026_007-record-...zip`).
- **Checks**: the SHA-256 and size of each raw-data file and certificate file, the SHA-256 of each certificate data file, and the hashes stored with each signature's content, certificate content, requirement assignment and approved specification, method or sampling plan version, are recomputed. A requirement assignment on hold stores no hash and is not checked. Other hashes the records hold are copied, not recomputed. A mismatch is copied as stored and reported on the first page and under Checks, not hidden, and the download still proceeds.
- **Checking a copy**: manifest.json and SHA256SUMS give the size and SHA-256 of every file in the folder; `sha256sum -c SHA256SUMS` in the folder checks them.
- **Audit**: each export adds the event `lot.record_exported` on the lot, with the purpose as its reason and the export ID, file name, the package's SHA-256 and size, the lot revision and the counts. The lot's revision does not change, and no other record changes. A later export lists the earlier exports in its audit trail.
- **Failures**: an empty purpose shows "This field is required."; more than 500 characters shows "Ensure this value has at most 500 characters (it has N)." If the printed copy cannot be produced, the page shows "The record could not be exported: its printed copy could not be produced. Nothing was recorded. Try again; if it fails again, tell your administrator." and nothing is recorded; the reason is written to the server log.
- **Size**: the package is built while you wait. A lot whose raw-data files total several hundred MiB can take longer than the server allows for one request (60 seconds in the provided container image); the export then fails and nothing is recorded.
- **Not enforced by this page**: whether a package serves as a true copy for the laboratory's records is part of the laboratory's validation of this function. The software does not sign or certify the package.

## Related pages

- [Issuing laboratory](/reports/issuer/)
- [Manufacturing batches](/manufacturing/)
- [Material lots](/lots/)
- Lot record (the lot page, which opens this page from **Export record**).
- [Audit trail](/audit/)
- Certificate version (each issued version included in the package).
- [Worksheets](/worksheets/)
