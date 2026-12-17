---
title: Certificate record
urls: reporting:detail
views: reporting.views.report_detail
templates: reporting/report_detail.html, reporting/_certificate.html
models: reporting.Report, reporting.ReportVersion, reporting.RecipientList, reporting.ListedRecipient, reporting.RecipientNotification, reporting.CertificateCheck, quality.Lot, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-17
summary: One certificate of analysis: its status, every issued version with its signer, the checks made of it, the current version as issued, the PDFs and their data, and once withdrawn the recipients to notify and their notices.
---

## Common tasks
### Download the certificate or an earlier version
1. Select [[Download PDF]] at the top of the page for the current version.
2. In [[Versions]], select a version to open it, or [[Download PDF]] on its row.
3. For the certificate's content as a JSON file, select [[Download data]] on its row.
### Amend an issued certificate
1. Select [[Amend certificate]]. It shows only to the quality role while the certificate is issued.
2. Review the changes on that page, then sign the amendment with your PIN.
### Withdraw a certificate that is no longer valid
1. Under [[More]], select [[Withdraw certificate]]. It shows only to the quality role while the certificate is issued.
2. On that page, list each recipient the certificate was sent to, then sign the withdrawal with your PIN.
### Settle each recipient of a withdrawn certificate
1. Tell a recipient shown as [[Waiting]] in [[Recipients to notify]], then select [[Record notification]] on its row.
2. If it cannot be told, select [[Cannot be notified]] on its row and sign why.
3. If someone was missed, select [[Add recipient]] and say how you found them.
### Issue a certificate that was not issued
1. Select [[Review and issue]]. It shows to the quality role while no version is issued, and reviews the certificate for this record's scope.
## Good to know
- A withdrawn certificate shows "Notification not recorded" until each listed recipient has a notice or a signed statement that it cannot be notified.
- Adding a recipient after the withdrawal puts the certificate back into Awaiting notification until that recipient is settled.
- A listed recipient, a notice and a signed statement cannot be changed or removed.
- A withdrawn certificate keeps every version and its PDF as issued, and is never amended. A new certificate for the lot gets a new number.
- The certificate shown is the stored version as issued, never rebuilt from today's records. An amendment adds a version; the earlier one stays.

## Purpose

One certificate of analysis series: its status, every issued version with who signed it, the current certificate as issued, its signatures and history, and, once withdrawn, the withdrawal, the recipients to notify and the evidence that each was told.

## Who can use it

- Sign-in required. Viewing requires **analyst**, **reviewer**, **quality**, **admin** or **auditor**.
- **Amend certificate**, **Withdraw certificate**, **Record notification**, **Add recipient**, **Cannot be notified**, **No recipient needs a notice** and **Review and issue**: quality only (an administrator without the quality role sees none of them; their pages refuse them). Without the quality role the Recipients to notify table has no actions column.
- The **History** panel is shown only to **quality**, **auditor** and **admin** users.

## Layout

- **Header**: breadcrumbs, certificate number, status (Not issued, Issued, Amended, Withdrawn), "N recipient waiting" or "N recipients waiting" while a listed recipient of a withdrawn certificate waits, "Current: version N" ("Last version N" once withdrawn), and actions. An amended certificate also opens the Record panel with the fact **Amended** (blue) and "Current version N; earlier versions stay on record unchanged" under it.
- **Withdrawn** (red notice, withdrawn certificates only): "This certificate was withdrawn on … by …. It is no longer valid and cannot be amended; every issued version and its PDF stay on record exactly as issued." with the reason and, when given, the reference.
- **Notification not recorded** (amber notice, while the certificate is Awaiting notification): with a listed recipient waiting, "A listed recipient is waiting for a notice. Tell each listed recipient that the certificate is withdrawn and record the notification, or sign that a recipient cannot be notified."; with no recipient listed and no reason recorded, "No recipient is listed. Add each recipient the certificate was sent to, or sign why no one outside the laboratory needs a notice."
- **Record**: Certificate, Lot (link, with material), Issued to ("General certificate (no named recipient)" when blank), Certificate for ("All of the lot's requirements", or "Scope X: the tests its specification states, with its limits"), Opened; once withdrawn also Withdrawn (time and signer), Withdrawal reference ("None given" when blank) and Reason for withdrawal; and the current PDF SHA-256 ("Last issued PDF SHA-256" once withdrawn).
- **Recipients to notify** (withdrawn certificates only), with the number listed and **Add recipient** (quality): a table of Recipient, Status, Listed and Details, oldest listed first, plus an actions column for quality users.
  - Status: **Notified** (green) once a notification names the recipient, even after a signed statement; **Cannot be notified** (grey) once the statement is signed; otherwise **Waiting** (amber).
  - Listed: the time, with the person who listed it under it, or "The upgrade".
  - Details: "Listed at withdrawal", "Added later: <reason>" or "Listed by the upgrade", and after a signed statement "Signed as cannot be notified by <signer> on <time>: <reason>".
  - When recipients are listed and a reason why no recipient needed a notice was recorded before, the line "Earlier statement that no recipient needed a notice: …" follows the table.
  - With no recipient listed and a reason recorded, the facts **No recipient needs a notice** (the reason) and **Recorded** (time, then ", signed by <signer>" for a signed statement, or ", with the withdrawal signed by <signer>" when it was given with the withdrawal).
  - With neither, the empty state "No recipient listed": "This certificate was withdrawn before recipients were listed, and it named no recipient. Add each recipient it was sent to, or sign why no one outside the laboratory needs a notice."
- **Recipient notifications** (withdrawn certificates only): Recipient, Notified on, Means (with the note under it), Evidence, Recorded (time, with who recorded it under it), oldest first; empty state "No notification recorded yet".
- **Checked since withdrawal** (amber notice, withdrawn certificates that a recipient checked without an account since): "A recipient still holds this certificate: version N was checked without an account on …, and the check answered that it is withdrawn. Make sure every recipient was told." It names the newest such check; staff checks show only in the table.
- **Versions** (once issued): Version, Kind, Status (Current, Superseded, or Withdrawn for the last version of a withdrawn certificate), Issued, Signed by, Reason, Files.
- **Checks** (once issued), with the number of checks: Checked (time to the second), Version (link), File (Certificate PDF or Certificate data), Answer (Current, Superseded, Withdrawn, as answered at that moment), By (the person, or "A recipient, without an account"); the 20 newest, with "The 20 newest of N checks are shown." when there are more. Empty state "Not checked yet" with **Check a certificate**.
- **Certificate**: the current version as issued, from its stored snapshot (same content as Review certificate).
- **Electronic signatures** (once issued): every signature of the certificate record (issued, amended, withdrawn) with signer, meaning, server time, bound revision and the start of the content hash.
- **History** (quality, auditor and admin only): audit events for this record, oldest first, or the empty state "No history yet".
- A record with no version says "No version has been issued. A draft record holds no evidence."
- Issue, check, signature, history and **Viewed** times use the laboratory time zone, with the offset at each instant outside UTC. Times in the issued certificate stay in UTC.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Download PDF** (header) | A version exists | Any viewer | Downloads the latest version |
| **Amend certificate** (primary) | Issued | Quality | Opens the amendment review page |
| **More** > **Withdraw certificate** | Issued | Quality | Opens Withdraw certificate |
| **Record notification** (primary) | Withdrawn, and at least one listed recipient is Waiting | Quality | Opens Record notification with the first waiting recipient chosen |
| **Add recipient** (Recipients to notify panel) | Withdrawn | Quality | Opens Add recipient |
| **More** > **No recipient needs a notice** | Withdrawn, no recipient listed and no reason recorded yet | Quality | Opens the signed statement that no recipient needs a notice |
| **Record notification** (row) | The recipient is Waiting | Quality | Opens Record notification with that recipient chosen |
| **Cannot be notified** (row) | The recipient is Waiting | Quality | Opens the signed statement that the recipient cannot be notified |
| **Record notification** (Recipient notifications panel) | Withdrawn, recipients listed and none Waiting | Quality | Opens Record notification for a further notice; no recipient is chosen |
| **Review and issue** | No version yet | Quality | Opens the review page for the lot, for this record's scope when it has one |
| Version link | Always, per version | Any viewer | Opens that version |
| **Download PDF** (table) | Always, per version | Any viewer | Downloads that version |
| **Download data** (table) | The version was issued with certificate data | Any viewer | Downloads that version's certificate data as JSON (see Certificate version) |
| **Check a certificate** (Checks empty state) | No check yet | Any viewer | Opens Check a certificate |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Certificate | `Report.number` | Text | — | `CoA-<lot number>-<sequence>` |
| Lot | `Report.lot` | Lot | — | Links to the lot record |
| Issued to | `Report.recipient` | Text | — | Recipient or general certificate |
| Certificate for | `Report.scope` | Text | — | The scope whose specification the certificate reports, or all of the lot's requirements when blank. Fixed when the record is opened |
| Opened | `Report.created_at`, `created_by` | Date and time, user | — | When and by whom the record was opened |
| Withdrawn | `Report.withdrawn_at`, withdrawal signature signer | Date and time, user | — | Server time of the withdrawal signature |
| Withdrawal reference | `Report.withdrawal_reference` | Text | — | The quality-system record behind the withdrawal, e.g. "IA-3" |
| Reason for withdrawal | `Report.withdrawal_reason` | Text | — | Reason given when the withdrawal was signed |
| Current PDF SHA-256 | `Report.current_pdf_sha256` | Hex | — | Checksum of the latest issued PDF |
| Recipient (Recipients to notify) | `ListedRecipient.name` | Text, max 160 | — | A person or company the certificate was sent to; unique on the certificate |
| Status (Recipients to notify) | `RecipientNotification.recipient`, `ListedRecipient.unreachable_reason`, `unreachable_at` | Notified, Cannot be notified, Waiting | — | Notified when a notification names the recipient exactly; Cannot be notified once the statement is signed |
| Listed, Details | `ListedRecipient.listed_at`, `listed_by`, `origin`, `reason`, `unreachable_reason`, `unreachable_at` | Date and time, user, choice, text | — | When and by whom the recipient was listed, how, the reason for one added later and any signed statement that it cannot be notified |
| No recipient needs a notice, Recorded | `RecipientList.no_recipient_reason`, `no_recipient_at` | Text, date and time | — | Why no one outside the laboratory needs a notice, given with the withdrawal or signed later |
| Recipient, Notified on, Means, Evidence, Recorded | `RecipientNotification.recipient`, `notified_on`, `means`, `note`, `evidence_ref`, `recorded_at`, `recorded_by` | Text, date, choice, user | — | Who was told of the withdrawal, when, how and where the evidence is kept |
| Kind | `ReportVersion.kind` | Issue, Amendment | — | First issue or later amendment |
| Status | `ReportVersion.number`, `Report.version_count`, `Report.state` | Current, Superseded, Withdrawn | — | Only the highest version is current; it shows Withdrawn once the certificate is withdrawn |
| Issued | `ReportVersion.issued_at` | Date and time | — | Server signing time in the laboratory time zone |
| Signed by | `ElectronicSignature.signer_name`, `meaning` | Text | — | Signer and meaning (issued, amended) |
| Reason | `ReportVersion.reason` | Text, first 80 characters | — | Reason given when signed |
| Checked, Version, File, Answer, By | `CertificateCheck.checked_at`, `version`, `matched`, `answer`, `checked_by` | Date and time, version, choice, choice, user or none | — | A check that found one of the versions, and what it answered then |

## Rules and hidden logic

New issues and amendments require approved laboratory details. The signature covers the version reviewed, the manufacturer and batch details available at receipt, any distinct supplier and any recorded date of manufacture. For lots made on site, the laboratory is the manufacturer. Earlier files stay as issued.

- For a test judged on sample units, check the plan, the numbered results and the overall outcome. The data file keeps the plan and the results in unit order. Earlier issued versions keep their original files.

- Totals for recipient notifications, checks and electronic signatures use the laboratory’s number format. Version numbers and the issued certificate stay unchanged.
- **One current series per lot and recipient**: further certificates for the same lot to a different recipient get their own record; the same recipient is amended, not reissued, even for another scope: a certificate for a different scope of the same recipient is refused until the open one is withdrawn. Once a certificate is withdrawn, a certificate issued again for the same lot and recipient is a new record with the next number.
- **Scope**: a certificate for one scope reports only that scope's specification and results, each with its limits and conformity; it is stored and shown that way, including after the lot's other requirements change.
- **Frozen content**: the certificate shown is the stored snapshot, never regenerated from today's records.
- **Amendments** add a version that supersedes the previous one; earlier versions stay available.
- **Withdrawal** is a signed, final transition (meaning withdrawn): the versions, their PDFs and checksums are unchanged and stay downloadable, and the amendment pages refuse the certificate ("This certificate was withdrawn; it is not amended. A new certificate for the lot is issued as a new numbered certificate.").
- **Recipients to notify**: the signed withdrawal lists each recipient, or gives the reason why no one outside the laboratory needs a notice. A certificate withdrawn before lists existed was listed by the upgrade: its Issued to and everyone already notified, with no person named. Listed recipients are never changed or removed.
- **Awaiting notification**: a withdrawn certificate is Awaiting notification while a listed recipient is Waiting, or while it lists no one and no reason says why no one needs a notice. The same rule drives the certificate list's filter, the QC flow board and the quality dashboard.
- **Recipient notifications** are append-only evidence and name a listed recipient exactly; recording one does not change the certificate's revision or signatures.
- **Statements**: "Cannot be notified" is signed on the listed recipient (meaning recipient unreachable) and "No recipient needs a notice" on the certificate's recipient list (meaning no recipient). Each is signed once, cannot be changed, and does not change the certificate's revision. Their signatures belong to those records, so they do not appear in this page's Electronic signatures panel; the signer and time show in Recipients to notify, and History shows `report.recipient_unreachable` or `report.no_recipient` with the reason.
- **Checks** are append-only too and change nothing on the certificate. Only a check that found a version is kept, and a recipient's checks without an account once a day for each version and answer; its answer is the one the certificate gave at that moment, so a later amendment or withdrawal does not change earlier rows. Nothing about a recipient who checked without an account is kept.
- **Footer line**: the certificate number, view time and viewer.
- **Audit events** shown include `report.opened`, `signed.issued`, `signed.amended`, `signed.withdrawn`, `report.recipients_listed` (written with the withdrawal), `report.recipient_added`, `report.recipient_unreachable`, `report.no_recipient`, `report.recipient_notified`, `report.downloaded` and `report.data_downloaded`.
- **Exported record**: the lot's exported record includes the recipient lists, listed recipients and notifications of its certificates.

## Related pages

- [Issuing laboratory](/reports/issuer/)

- [Certificates of analysis](/reports/)
- Certificate version, Amend certificate, Withdraw certificate, Record notification, Add recipient, Recipient cannot be notified, No recipient needs a notice, Check a certificate, the lot record ([Material lots](/lots/)).
