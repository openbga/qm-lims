---
title: Scan
urls: labels:scan, labels:label
views: labels.views.scan, labels.views.label
templates: labels/scan.html
models: quality.Lot, quality.Sample, sampling.SampleAliquot, quality.Reassessment, stability.ReserveSample, stability.Study, stability.StorageLocation, laboratory.ReagentLot, laboratory.Equipment, analytical.QCBatch
reviewed: 2026-12-15
summary: Scan a label's QR code, or type an identifier, to open its record. Also how Print label on a record page gives that record's label as a PDF. Scanning and printing change nothing.
---

## Common tasks
### Open a record from its label
1. Open [[Scan]] under Work, with the cursor in [[Identifier]].
2. Scan the label's code, or type the identifier, then select [[Open]].
3. When one record has that identifier, it opens at once.
### Choose between records that share an identifier
1. Scan or type the identifier. When several kinds of record share it, [[Records with this identifier]] lists them.
2. Select the identifier of the record you want.
### Print a label for a record
1. Open the record and select [[Print label]]. It may sit under [[More]].
2. Choose the printer and the number of copies in the browser's print dialog.
### Deal with a label that is not found
1. Read [[Not found]]. It names the kinds of record searched.
2. Check the label, or type the identifier printed under its code, then select [[Open]].

## Good to know
- A scanner that types what it reads opens the record when it sends Enter. Assumption: set the scanner to the computer's keyboard layout, or it may type other characters.
- An exact match wins. Capitals and small letters are compared only when nothing matches exactly.
- The field is empty after each lookup, so the next scan is never added to the last one.
- A label that does not fit your label stock is never cut: a long container list becomes a count, otherwise the record page says why and nothing prints.
- Scanning and printing leave no entry in the audit trail and change no record.

## Purpose

Open a record from the identifier on its label, and print a label for a record. The QR code on a label holds exactly the identifier printed beside it. This file also covers the label download opened by **Print label** on six record pages.

## Who can use it

- Sign-in required. **Analyst**, **reviewer**, **quality**, **admin** and **auditor** can scan and print labels; other users receive 403.
- Only GET requests are accepted on both endpoints.
- Printing a label is offered to every reader of the record, in every state of the record.

## Layout

- Heading "Scan" and a line that says what the page does.
- When nothing matched: a warning labelled **Not found** that names the identifier and the kinds searched.
- When several records matched: the panel **Records with this identifier**, a table with Identifier, Record and Details.
- Form: **Identifier** (focused, with its hint) and the button **Open**.
- The label download has no page of its own; it returns a PDF, or returns to the record page with an error message.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Open** | Always | Analyst, reviewer, quality, admin, auditor | Looks the identifier up. One match redirects to its record; several are listed; none shows **Not found** |
| Identifier in the list | Several records matched | Same | Opens that record |
| **Print label** (on a record page) | Sample, aliquot, reserve sample, storage location, reagent or standard lot, equipment records | Same | Returns the label as a PDF of one page, named `label-<identifier>.pdf`, to print from the browser |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Identifier | — | Text, max 120 | Yes | The code on a label or a typed identifier. Hint: "Scan the code on a label, or type a lot number, a sample reference or another identifier, then press Enter." Empty gives "Scan a label, or type an identifier." |
| Identifier (result) | `Lot.number`, `Sample.reference`, `SampleAliquot.identifier`, `Reassessment.sample_reference`, `ReserveSample.identifier`, `Study.identifier`, `StorageLocation.code`, `ReagentLot.identifier`, `Equipment.asset_id`, `QCBatch.number` | Text | — | The identifier each kind of record is found by |
| Record | — | Text | — | The kind: Lot, Sample, Aliquot, Reassessment or additional testing sample, Reserve sample, Stability study, Storage location, Reagent or standard lot, Equipment, QC batch |
| Details | — | Text | — | A short description of the record, such as its lot, material and state |

## Rules and hidden logic

- A sample reference used for additional testing opens its AT-n record. For a reserve withdrawal use the custody identifier to find that testing.

- **Lookup**: the identifier is trimmed. Exact matches are searched across all kinds; only when there are none, matches that differ only in case. A kind lists at most 20 records for one identifier. Nothing is written, not even an audit event.
- **Outcome**: exactly one record redirects to its page. Several are listed in the order Lot, Sample, Aliquot, Reassessment or additional testing sample, Reserve sample, Stability study, Storage location, Reagent or standard lot, Equipment, QC batch. None shows the **Not found** warning. An empty field is refused with status 422.
- **Label size**: the deployment's `LABEL_SIZE` setting, set by the deployer, gives the label stock (default 57 × 32 mm, landscape). A label is one page of that size, with the QR code on the left and the text beside it.
- **Text size**: the text takes the largest size from 4.5 to 9 pt at which the label stays on one page. Nothing is cut.
- **Short form**: a sample label whose full text does not fit even at 4.5 pt prints Containers as "N of M, listed in the record" instead of the list.
- **Refusal**: if it still does not fit, you return to the record page with the error "The label could not be printed. The ... label does not fit the label stock (W × H mm) even in the smallest text. Set LABEL_SIZE to a larger stock." A code whose modules would print under 0.25 mm, an invalid LABEL_SIZE and a renderer failure also return there with the reason.
- **Unknown kind**: a label kind other than sample, aliquot, reserve, location, reagent or equipment, or a missing record, gives 404.
- **Sample label**: Sample or Resample, the identifier, Material, Lot, and from the sampling record in force Containers, Sampled and By (the sampler it names). Without a sampling record, Collected instead. Status "Rejected on receipt" or "Disposed of" when it takes no more tests.
- **Aliquot label**: the identifier, Material, Lot, Sample (the sample it was taken from), Quantity, Taken, By and For (what it is for; left off when the label is too small). Status "Used up", "Disposed of" or "Withdrawn" once ended.
- **Reserve sample label**: the identifier, Material, Lot, Container, Quantity, Retained and the Storage condition of its current location; once disposed of, Status "Disposed of" instead of Storage.
- **Storage location label**: the code, Name, Condition and the Equipment asset number, when it has one; Status "Retired" once retired.
- **Reagent label**: titled Volumetric solution, or the kind of lot. A purchased lot shows Supplier, Received and Opened; a prepared solution shows Prepared (the day) and Recorded by. Then Purity when assigned, Factor and the day it was standardized for a volumetric solution, Expiry, Use until when it differs from the expiry, Storage, and Status when the lot is awaiting release, rejected, used up, failed in use or expired.
- **Equipment label**: the asset number, Description, Category and Location. A passing calibration shows Calibrated and Due; a failed one shows "Calibration" with "failed" and its day; none accepted shows "Calibration none accepted". Status appears when the equipment is not in service. Calibration is read when the label is printed.
- **Empty values** are left off the label. Copies and the printer are chosen in the browser's print dialog.
- Not enforced by this page: that the scanner sends Enter or matches the keyboard layout. Assumption: set the scanner to the computer's layout and to send Enter after the code.

## Related pages

- Sample record, Aliquot record, Reserve sample record, Storage location record, Reagent lot record, Equipment record (each has **Print label**)
- Lot, Reassessment, Additional testing, Stability study and QC batch records (opened by a scan; they have no label)
