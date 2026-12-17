---
title: Withdraw certificate
urls: reporting:withdraw
views: reporting.views.withdraw
templates: reporting/withdraw.html
models: reporting.Report, reporting.ReportVersion, reporting.RecipientList, reporting.ListedRecipient, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-17
summary: Sign the withdrawal of an issued certificate of analysis and list who must be told. Quality only. The certificate stops being valid; every issued version and its PDF stay exactly as issued.
---

## Common tasks

### Withdraw the certificate

1. Check the certificate, lot, recipient and current version shown.
2. Enter the [[Reference]] of the record behind the withdrawal, if there is one.
3. In [[Recipients to notify]], keep the named recipient and add everyone else it was sent to, one per line. Then enter the [[Reason for withdrawal]].
4. Enter your [[Signing username]] and [[Signature PIN]], then select [[Sign and withdraw]]. On the certificate record, record a notification for each recipient.

### Withdraw a certificate that was never sent out

1. Empty [[Recipients to notify]] and say in [[Why no recipient needs a notice]] why no one outside the laboratory needs one.
2. Complete the reason, username and PIN, then select [[Sign and withdraw]].

### Find out why you cannot withdraw

1. If [[Not permitted]] shows, read the reason and select [[Back to record]].

## Good to know

- Withdrawal is final. A withdrawn certificate is never amended or issued again.
- Nothing issued changes: every version and its PDF stay on record and can still be downloaded.
- The certificate stays Awaiting notification until each recipient you list has a notification or a signed statement that it cannot be notified.
- The quality person who issued the certificate may withdraw it.
- A new certificate for the same lot and recipient can be issued afterwards. It gets a new number.

## Purpose

Sign a certificate of analysis with meaning **withdrawn**: it stops being valid when you sign. Every issued version and its stored PDF are kept unchanged. The withdrawal lists the recipients to notify, or says why no one needs a notice, and the certificate then waits for each listed recipient to be settled.

## Who can use it

- Sign-in required. **quality** role only; others, and an account holding only Admin, receive 403.
- Refused with the reason and no PIN control (403): "Only an issued certificate can be withdrawn." (a record with no issued version) and "This certificate is already withdrawn.".
- The **Withdraw certificate** item shows under **More** on the certificate record only to quality users while the certificate is issued.
- Not enforced by this page: a different person from the issuer. Withdrawal protects the recipient, so there is no independence rule.

## Layout

- Breadcrumbs (Certificates, the certificate number, Withdraw), then a signing dialog (a plain card without JavaScript): the record and revision, what the withdrawal means, the facts Certificate, Lot (with material), Issued to ("General certificate (no named recipient)" when blank) and Current version (number, issue time and signer), the signer, the PIN link, the form, **Cancel** and **Sign and withdraw** (outlined in red). Opening the page never signs.
- **Denied**: the facts, a red "Not permitted" notice with the reason and **Back to record** (403).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and withdraw** | Not denied | Quality | Signs with meaning **withdrawn** and writes the recipient list; returns to the certificate record with "CoA-… withdrawn; every issued version is kept. Record the notification of each listed recipient." |
| **Cancel** / Escape | Always | Any | Returns to the certificate record; nothing is signed |
| **Back to record** | Denied | Any | Returns to the certificate record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Certificate, Lot, Issued to, Current version | `Report.number`, `Report.lot`, `Report.recipient`, latest `ReportVersion` | Display | — | What the signature binds |
| Reference | `Report.withdrawal_reference` | Text, max 200 | No | The impact assessment, deviation or other quality-system record behind the withdrawal, e.g. "IA-3" |
| Recipients to notify | `ListedRecipient.name` (one row per line) | Text, one name per line, max 4000 in all and 160 per name | One of this or the next | Each person or company the certificate was sent to, starting with its named recipient. Starts as Issued to (empty for a general certificate). Blank lines and repeated names are ignored; surrounding spaces are trimmed |
| Why no recipient needs a notice | `RecipientList.no_recipient_reason` | Text, max 2000 | One of this or the previous | Only when the certificate was sent to no one outside the laboratory: leave the recipients empty and say why |
| Reason for withdrawal | `Report.withdrawal_reason`, audit event reason | Text, max 2000 | Yes | Why the certificate is no longer valid. Kept with the signature and shown on the certificate record |
| Signing username | — | Text | Yes | Must equal your own username |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature |
| Expected revision (hidden) | `Report.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- Meaning text: "You withdraw this certificate: it stops being valid when you sign, and it cannot be amended afterwards. Every issued version and its PDF stay on record exactly as issued. List each recipient the certificate was sent to: it awaits notification until each has a recorded notice or a signed statement that it cannot be notified."
- **Recipient validations** (inline, your entries kept): "List each recipient the certificate was sent to, or say below why no one outside the laboratory needs a notice." (both empty); "Leave this empty when you list recipients, or remove the recipients." (both given); "<start of the name>…: a recipient name has at most 160 characters." (a line that is too long).
- **Checked again when signing**, under the certificate's lock: the certificate is still issued and still at the revision you opened ("Record changed. Reload and review before signing." otherwise). A blank reason is refused ("This field is required.").
- **Identity, session and PIN**: you must type your own username and re-enter your signature PIN; a wrong username, wrong PIN, expired session or locked PIN is refused inline and nothing changes. Failed PIN attempts are counted and audited even though the withdrawal is refused (five failures lock the PIN for 15 minutes).
- **Effect**: one transaction sets the state to Withdrawn with the signing time, the reason and the reference, raises the revision by 1, writes the audit event `signed.withdrawn` and an immutable signature bound to the new revision. The same transaction writes the recipient list: each name as "Listed at withdrawal" by you at the signing time, or the reason why no recipient needs a notice, and the audit event `report.recipients_listed`. The versions, their PDFs and checksums, and the head's current checksums are not changed.
- **Database guard**: the withdrawal details can be set only by this transition, from issued, with one revision step and the versions unchanged; a withdrawn certificate never changes again and is never deleted. At commit the database also checks that the withdrawal wrote its recipient list at the withdrawal time, listing recipients or giving a reason, not both.
- **Afterwards**: the certificate is Awaiting notification until each listed recipient has a notification or a signed statement that it cannot be notified. Quality can add a recipient found later on the certificate record. The certificate cannot be amended. Issuing a certificate for the same lot and Issued to creates a new certificate record with the next number; the withdrawn one keeps its number.

## Related pages

- Certificate record (Cancel returns here), Record notification, Add recipient, Recipient cannot be notified, No recipient needs a notice
- [Certificates of analysis](/reports/)
- [Signature PIN](/signature-pin/)
