---
title: Reagent lot record
urls: laboratory:reagent_detail
views: laboratory.views.reagent_detail
templates: ops/record.html
models: laboratory.ReagentLot, laboratory.StockItem, laboratory.StockEntry, laboratory.GrowthPromotionCheck, laboratory.ReagentCertificate, laboratory.ResourceUse, trending.Chart, trending.Evaluation, core.ElectronicSignature
reviewed: 2026-12-09
summary: One reagent, standard or prepared solution lot: provenance, last day of use, release state, quantity in stock, certificates, growth-promotion checks, lots used, standardizations, preparations from it and uses.
---

## Common tasks
### Release the lot for use
1. Select [[Release for use]]. It shows to a reviewer, on a lot awaiting release that someone else recorded, opened and attached files to.
2. Sign with your PIN on that page.
3. A culture medium needs a passing check first: select [[Record growth-promotion check]] and enter the results. See [[Growth-promotion checks]] and [[Growth-promotion results]].
4. If the test was not valid, a quality person who did not record the check selects [[Set aside check read]] with its day.
### Record opening, standardization, certificate or requalification
1. Select [[Record opening]] and enter the day on that page. It shows to the analyst and quality roles on a purchased lot not yet opened.
2. For a volumetric solution select [[Record standardization]] and enter the factor. It then appears under [[Standardizations]].
3. Or select [[Attach certificate]] and choose the file. It then appears under [[Certificate files]].
4. For an expired lot select [[Record requalification]]. A quality person who did not record it signs [[Approve requalification]]; see [[Requalifications]].
### Take the lot out of use and assess it
1. Select [[Record used up]] when the lot is finished (released lots only), or [[Reject lot]] when it must not be used.
2. Give the reason on that page. Rejection shows until the lot is rejected; once the lot has been used, only quality sees it, and signs.
3. For a failed lot quality selects [[Assess impact]] (under [[More]] unless it is the main action) and checks the period and title; see [[Impact assessments]].
### Keep track of the quantity in stock
1. See [[In stock]] in the details and the [[Stock]] section. Select [[Record use]] for a quantity taken, or [[Record stock count]] under [[More]] for what was found.
2. Select [[Change stock reminder]] (under [[More]]) to set the level at which Reminders lists the lot as low.
3. Select [[Set stock item]] (or [[Change stock item]]) under [[More]] to add the lot's stock to a stock item and its reorder level.
### Trace where the lot went or print its label
1. See [[Preparations from this lot]] for solutions made from it, with the quantity taken, and [[Uses]] for the latest work it was used for.
2. For a prepared solution, see [[Lots used]] and select a lot to open it.
3. Select [[Print label]] to print the lot's label (name, lot, dates, expiry, storage) from the browser.
## Good to know
- The last day of use is the expiry date, the end of the in-use period when first, or an approved requalification's day. A requalification changes nothing until approved.
- A culture medium is released only on a passing growth-promotion check; until then Release for use is not offered. Out-of-trend alerts of its checks are shown but do not block release.
- Rejection is permanent. Once a lot was used, even by a quantity recorded as used, quality rejects it with a signature and its results wait for an impact assessment.
- In stock reads Not counted until a stock count is recorded. Low in stock shows once what is left is at or below the reminder level.
- A stock item adds up what is left of all the lots that name it. Analyst and quality set it from the lot while the lot is in use.

## Purpose

Provenance, release state, quantity in stock, the lots a solution was prepared from, its standardizations, preparations and recorded uses of one lot.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- Action buttons are shown only to roles that can use them; the server checks again.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action buttons, and the server refuses every action (403). Admin plus a laboratory role keeps that role's actions; independence rules (no self-review) apply to everyone.

## Layout

- **Header**: breadcrumbs, title (the name), identifier and state label (Rejected, Awaiting release, Used up, Expired, Expiring soon or Released), action buttons. A rejected lot also shows a red notice: "This lot cannot be used; prepared solutions from it are also blocked." When it was used, the notice adds "It was used from DAY: each result recorded with it or with a solution prepared from it is held from review and approval until a concluded impact assessment of this lot decides whether it was affected." and, when no assessment names it other than a withdrawn one, "No assessment of this lot has been started."
- **Notice under the header** for a lot that cannot be used: **Expired** (red), **Awaiting release** (blue), **Not opened** (blue, a lot with an in-use period whose opening is not recorded) or **Not standardized** (blue, a released volumetric solution with no standardization), with the reasons the system gives when the lot is chosen for work (for example "Lot has not been independently released for use.", "Lot expired after YYYY-MM-DD." or "Lot has an in-use period of 30 days: record the day it was opened before it is used." or "Volumetric solution with no standardization recorded: record its standardization and factor before it is used."). While a requalification awaits approval, a blue notice **Requalification awaiting approval** (or, added to another notice) reads "A requalification to YYYY-MM-DD, recorded by NAME, awaits approval by a quality person who did not record it. Until then the lot's last day of use stays YYYY-MM-DD." When it can no longer be approved (its new day has passed, or is no longer later than the last day of use), the notice says "A requalification to YYYY-MM-DD, recorded by NAME, cannot be approved:" with the reason and "Withdraw it.", and **Approve requalification** is not offered. Rejecting the lot or recording it used up withdraws a requalification awaiting approval, with the reason "The lot was rejected." or "The lot was recorded as used up." A culture medium awaiting release shows **Growth promotion**: blue with "Culture medium with no growth-promotion check: record one, read before the lot is released." when no check in force exists, and amber only when a check in force failed ("A growth-promotion check of this culture medium, read on YYYY-MM-DD, failed: reject the lot, or a quality person who did not record the check sets it aside when the test itself was not valid."); when a check in force passed it shows **Awaiting release** (blue) with "A growth-promotion check of this culture medium passed: a reviewer who recorded neither the lot nor its checks, and set none aside, releases it." Any other reason the lot waits (for example an opening to record) follows the growth text in the same notice. A used-up lot shows **Used up** (blue): "This lot takes no further use and no solution is prepared from it; solutions already prepared from it keep their own dates." When a culture medium's checks raised out-of-trend alerts that no evaluation has concluded, the notice adds, or alone shows as **Out-of-trend alerts** (amber): "Out-of-trend alerts of this lot's growth-promotion results: <quantity> of <organism strain> (<result>, read YYYY-MM-DD) on TC-n, not evaluated" (or "under evaluation in OOT-n, not concluded"), one per alert, then "Quality evaluates them; they do not block the release."
- **Details** start with **Last day of use**: the date, with "(end of the in-use period)" added when that period ends before the expiry date or "(requalified on YYYY-MM-DD)" after an approved requalification, and for a prepared solution what set it in brackets ("last day of use of LOT", "end of its period from preparation", "set earlier than the calculated YYYY-MM-DD" or "set at preparation" for a solution recorded without a period); while the lot is expired or expiring soon the status label in its tone (Expired red, Expiring soon amber) with the date under it. Then Kind (", volumetric" is added for a volumetric solution and ", culture medium" for a culture medium), Factor (volumetric only: the factor and the day it was standardized, or "Not standardized"), then for a received lot Supplier (a link to the supplier record when the lot names one from the register), Supplier lot, Received, Expiry date, Storage condition, In-use period after opening and Opened; for a prepared solution Batch number, Prepared, Period from preparation and Storage condition (no Supplier, Expiry date, In-use or Opened facts); then **In stock** (what is left in the unit it is counted in, with the **Low in stock** warning and the quantity under it once it is at or below the reminder level; "Not counted" until the first stock count; hidden once the lot is rejected or used up) and **Stock reminder** (a lot in use with a level set), **Stock item** (the item's code, linking to its record, with its name under it, when the lot names one), then Used up and the other facts in Fields. A fact with no value is not shown.
- **Requalifications** (reagents and reference standards only), latest first: Tested on, New last day of use, Procedure, Status (Awaiting approval, Approved or Withdrawn), Decided (for an approved one: when, by whom and the last day of use it replaced; for a withdrawn one: when, by whom and the reason), Recorded (time and person) and Evidence. On a narrow screen Evidence and Recorded give way first, then Decided. Empty: "No requalification is recorded. Where the laboratory's procedure allows it, a released lot is requalified: a quality person signs a later last day of use on the evidence another person records."
- **Growth-promotion checks** (culture media only), latest first: Read on, Procedure, Outcome (Passed, Failed or Set aside), Approved lot compared with (link, with its name), Reference medium (link, with its name), Recorded (time and person), Set aside (when, by whom and the reason) and Note. On a narrow screen or beside the help, Note, Set aside, Recorded, Reference medium and Approved lot compared with give way first, then Procedure. Empty: "No growth-promotion check is recorded. The medium is released only once a check of it passed."
- **Growth-promotion results** (culture media only), the results of each check, newest check first: Organism (with the strain under it), Checks, Inoculum in CFU, Found, Result (Passed or Failed), Check read on ("(set aside)" is added for a set-aside check) and Incubation. Found is, for a counted result, the mean colonies with each plate's count and the percentage of the inoculum or of the approved lot's count; for a productivity ratio, the ratio with the colonies on the medium and on the reference medium and the minimum (for example "Ratio 0.86: 175 colonies on the medium (plates 85, 90), 204 on the reference medium (plates 100, 104); minimum 0.7"); for a selectivity factor, the factor ("at least" when nothing grew on the medium) with the highest dilutions with growth and the minimum; otherwise what was observed, such as "Score 1, weak growth". On a narrow screen or beside the help, Inoculum, Check read on and Incubation give way first, then Checks; Found wraps and stays shown. Empty: "No result is recorded."
- **Trend charts** (culture media only): the charts of media performance that follow this medium (lots of the same name, any case): Chart (TC-n link), Test organism (with the strain), Quantity, and This lot: "N alerts not concluded" (red) for alerts this lot's checks raised that no evaluation has concluded, otherwise "No approved limits" (neutral) or "No open alert" (green). Empty: "No trend chart of media performance follows this medium yet."
- **Certificate files**: file name (download link), What it is, Size, SHA-256, Attached (time and person). Empty: "No certificate file is attached. The certificate reference above, if any, names the document kept elsewhere."
- **Lots used** (prepared solutions only): Lot (link, with its name), Quantity taken ("Not recorded" on solutions recorded before quantities were kept), Last day of use at preparation, Factor at preparation (for a volumetric lot used: its factor and standardization day then). Empty: "No lot is recorded for this solution."
- **Standardizations** (volumetric solutions only), latest first: Standardized on, Factor, How, Recorded (time and person). Empty: "No standardization is recorded: the solution is not used until one is."
- **Stock** (shown for a lot in use, and for any lot with entries): Recorded, Entry (Received, Prepared, Stock count, Used, Taken for a preparation or Written off; a quantity taken links the solution prepared with it), Change (signed, for example "+500 mL" or "−12.5 mL"), Left, Why (the note or reason), As given (the quantity and unit as entered, for uses, later counts and quantities taken) and By. On a narrow screen As given and By give way first. Latest 50 entries, newest first, with a note "The latest 50 of N entries, newest first." when there are more. Empty: "The stock of this lot is not counted. Record a stock count to start counting it: from then on, uses, preparations from it and counts change what is left."
- **Preparations from this lot**: Identifier (link, with the name), Quantity taken, Prepared, State for every solution that lists this lot among its lots used, newest preparation first. Empty: "No prepared solution lists this lot among the lots used."
- **Uses**: the latest 25 (used, work, activity, by; the Work label is the sample reference for sample work; for an analytical test its label, lot number and sample reference, linking to the test; for a QC batch "QC batch <number>", linking to the batch; otherwise the raw context as recorded). Empty: "No use recorded."
- **Impact assessments**: the assessments whose cause is this lot, newest first: Assessment (identifier with its title), Period of concern (from to until) and Status. Empty: "No impact assessment names this lot as its cause."
- **Signatures**: signer, meaning, server time, record and bound revision, content hash prefix; "No signatures yet."
- **History**: audit events in order with changes, reasons and actors; "No history recorded."

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Release for use** | Awaiting release; not recorded by you, its opening not recorded by you and none of its certificate files attached by you | Reviewer | Opens the release signing page |
| **Record growth-promotion check** | Culture medium awaiting release; the primary button while no check in force passed or one in force failed | Analyst, Quality | Opens the Record growth-promotion check form |
| **Set aside check read YYYY-MM-DD** | Lot awaiting release, with a check in force recorded by someone other than you: the latest failed one, otherwise the latest; under **More** when it passed | Quality | Opens the Set aside growth-promotion check signing page |
| **Approve requalification** | A requalification awaits approval, you did not record it, and the lot still allows it; the primary button | Quality | Opens the approval signing page |
| **Record requalification** | Released reagent or reference standard, not used up, no requalification awaiting approval; the primary button when the lot is Expired, otherwise under **More** | Analyst, Quality | Opens the Record requalification form |
| **Withdraw requalification** | A requalification awaits approval; under **More** | The person who recorded it, or Quality | Opens the reason form |
| **Record standardization** | Volumetric solution not rejected or used up; the primary button when released and not yet standardized | Analyst, Quality | Opens the Record standardization form |
| **Record opening** | Lot not rejected or used up, not a prepared solution, opening not recorded; it is the primary button on a released lot with an in-use period, unless the lot is Expired or a requalification you may approve awaits approval | Analyst, Quality | Opens the Record opening form |
| **Print label** | Always | Analyst, reviewer, quality, admin, auditor | Opens the label as a PDF to print: name, lot, supplier or preparation (with who recorded it), purity, a volumetric solution's factor, expiry, storage, and the status when the lot is not to be used. Under More when the page already shows three secondary actions. Changes nothing |
| **Record use** | Released lot, not used up, fit for use now, whose stock is counted | Analyst, Reviewer, Quality | Opens the Record use form |
| **Record stock count** | Lot not rejected or used up; always under **More** | Analyst, Reviewer, Quality | Opens the Record stock count form |
| **Change stock reminder** | Lot not rejected or used up whose stock is counted; under **More** | Analyst, Quality | Opens the Change stock reminder form |
| **Set stock item** / **Change stock item** | Lot not rejected or used up; under **More**. Reads Change stock item when the lot names an item | Analyst, Quality | Opens the stock item form of the lot |
| **Attach certificate** | Lot not rejected or used up | Analyst, Quality | Opens the Attach certificate form |
| **Record used up** | Released lot, not used up | Analyst, Reviewer, Quality | Opens the reason form |
| **Reject lot** | Not already rejected (a used-up lot too); for a lot that was used, to Quality only | Analyst, Reviewer, Quality (Quality only once the lot was used) | Opens the reason form, or for a used lot the signing page |
| **Trend chart of media performance** | Culture medium with a growth-promotion check, set aside or not; under **More** | Quality | Opens New trend chart of media performance. Changes nothing on this record |
| **Assess impact** | Quality role. The main action when the lot is rejected, was used and no assessment names it (a withdrawn one does not count); otherwise under **More** | Quality | Opens New impact assessment with this reagent or standard lot chosen. Changes nothing on this record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Kind, Supplier, Supplier lot / Batch number | `ReagentLot.kind`, `.registered_supplier`, `.supplier`, `.lot_number` | Text | — | Identity. Supplier is the register supplier (link) or, on a lot recorded without one, the name typed then; not shown for a prepared solution, whose number is shown as Batch number |
| Factor | `Standardization.factor`, `.standardized_on` | Decimal with day | — | Volumetric solutions: the factor that holds now, or "Not standardized" |
| Period from preparation | `ReagentLot.period_days` | Days | — | Prepared solutions with a period |
| Last day of use | `ReagentLot.last_use_on` | Date, inclusive | — | Computed by the database: the expiry date, or the opening day plus the in-use days minus one when that is earlier. After an approved requalification, the requalified day replaces the expiry date: a lot opened before the approval takes it, and a lot opened after it still ends its in-use period first when that comes earlier. For a solution the expiry date is the calculated or earlier day set at preparation |
| Received / Prepared, Expiry date | `ReagentLot.received_on`, `.expiry_date` | Dates, inclusive | — | Provenance and the date from the label; the expiry date is shown for a received lot only (a solution's is its last day of use) |
| Storage condition | `ReagentLot.storage_condition` | Text | — | Blank on lots recorded before it was asked for |
| In-use period after opening | `ReagentLot.in_use_days` | Days | — | Shown when set |
| Opened | `ReagentLot.opened_on`, `.opened_by` | Date and person | — | The opening day and who recorded it; "Not recorded" on a purchased lot not yet opened; blank for a prepared solution |
| Used up | `ReagentLot.used_up_at`, `.used_up_by` | Time and person | — | Shown once recorded |
| Certificate files | `ReagentCertificate.filename`, `.description`, `.size`, `.sha256`, `.uploaded_at`, `.uploaded_by` | File list | — | Files kept unchanged with their checksum |
| Culture medium | `ReagentLot.culture_medium` | Yes or no | — | Shown as ", culture medium" in Kind. Set when the lot is recorded; the lot is then released only on a passing growth-promotion check |
| Growth-promotion checks | `GrowthPromotionCheck.read_on`, `.procedure`, `.passed`, `.compared_with`, `.reference_medium`, `.results`, `.note`, `.state`, `.set_aside_by`, `.set_aside_at`, `.set_aside_reason` | List | — | What was recorded for the medium; never edited |
| Assigned purity | `ReagentLot.assigned_purity`, `.purity_unit` | Decimal with unit, trailing zeros trimmed | — | Certified or assigned value; blank when none |
| Preparation | `ReagentLot.preparation_note` | Text | — | Diluent, amounts and calculation |
| Certificate | `ReagentLot.certificate_ref`, `.certificate_url` | Link (reference as label) or text | — | External evidence; untrusted link |
| Recorded by | `ReagentLot.recorded_by` | User | — | Who recorded the lot |
| Released | `ReagentLot.released_at` | Time with zone | — | Signature time of release; blank until released |
| Requalified last day of use | `ReagentLot.requalified_until`, `.requalified_at` | Date and time | — | Set by an approved requalification; shown through the Last day of use fact |
| In stock | `StockEntry.balance`, `.unit` | Decimal with unit | — | The balance of the latest stock entry; "Low in stock" (warning) when at or below the reminder level. Not shown for a rejected or used-up lot |
| Stock reminder | `ReagentLot.stock_reminder` | Decimal in the stock's unit | — | The level at or below which Reminders lists the lot; shown for a lot in use when set |
| Stock item | `ReagentLot.item` | Link (code, name under it) | — | The stock item the lot is a lot of; blank when it names none. Opens the stock item record |
| Stock entries | `StockEntry.kind`, `.change`, `.balance`, `.unit`, `.entered_quantity`, `.entered_unit`, `.note`, `.recorded_by`, `.recorded_at` | List | — | Append-only history of the quantity; the first entry is the quantity received, prepared or first counted |
| Revision | `ReagentLot.revision` | Integer | — | Rises on release, each growth-promotion check recorded or set aside, rejection, opening, standardization, requalification approval, used up, each attached file, each change of the stock reminder and each setting, change or removal of the stock item. Stock uses and counts do not raise it, except that emptying a released lot records it used up |

## Rules and hidden logic

- **Buttons**: Release for use shows to Reviewers other than the recorder, the person who recorded the opening and anyone who attached a certificate file, on lots awaiting release (for a culture medium, not while it lacks a passing growth-promotion check or a failed one is in force); Record standardization (volumetric solutions that are not rejected or used up), Record opening and Attach certificate to Analyst and Quality; Record used up to Analyst, Reviewer and Quality on a released lot; Reject lot to Analyst, Reviewer and Quality on any lot not yet rejected that was never used, and to Quality alone once it was used (a recorded use, a solution prepared from it, or a use of such a solution), including released and used-up ones. The server re-checks on open and save.
- **Stock buttons**: Record use to Analyst, Reviewer and Quality on a released lot that is not used up, is fit for use now and whose stock is counted; Record stock count to the same roles on any lot neither rejected nor used up; Change stock reminder to Analyst and Quality on a counted lot in use; Set stock item or Change stock item to Analyst and Quality on any lot neither rejected nor used up, counted or not. The server re-checks on save.
- **Growth-promotion buttons**: Record growth-promotion check to Analyst and Quality on a culture medium awaiting release; Set aside check to Quality, for a check someone else recorded. The server re-checks on open and save.
- **Requalification buttons**: Approve requalification to Quality users other than the recorder; Record requalification to Analyst and Quality; Withdraw requalification to the recorder and to Quality. Only one requalification awaits approval at a time. The server re-checks on open and save.
- **Trend alerts**: worked out each time from the charts of media performance that follow the lot's medium; an alert is listed until an evaluation covering it is concluded. They do not hold the lot, block its release or stop its use.
- **State label** (one, in this order): Rejected, Awaiting release, Used up, Expired (last day of use passed), Expiring soon (within 30 days), Released. The label looks at this lot only.
- **Used**: a lot is refused for work when it is used up, has an in-use period and no opening recorded (or dated in the future), is past its last day of use (the one in force: after a requalification, the requalified day), is a volumetric solution with no standardization, is a culture medium with no passing growth-promotion check recorded by then, or any lot it was prepared from (at any depth) is rejected, not released or past its last day of use.
- Signatures and history are those of this lot, of its requalifications (recorded, approved with the meaning `requalified`, withdrawn) and of its growth-promotion checks (recorded, set aside with the meaning `set_aside`). An unknown ID returns 404.

## Related pages

- Release, opening, standardization, growth-promotion check (record, set aside), requalification (record, approve, withdraw), certificate, used-up and reject pages (use the action buttons); lots used and preparations link to their own records
- [Scan](/scan/)
- [Resource use](/laboratory/uses/)
- [Reagents and standards](/laboratory/reagents/)
- [Stock items](/laboratory/stock-items/) and Set stock item (from the action button)
- Trend chart records (Trend charts section) and New trend chart of media performance (under More)
